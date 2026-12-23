import { randomBytes } from "node:crypto";
import { locked, mkdirState, removeLink } from "./atomic.js";
import { encodeUtf8 } from "./bytes.js";
import { Ctx, isObject, isValidName } from "./ctx.js";
import type { Entry } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { fsCode, isAbsent, isLink } from "./fs.js";
import { loginAt, loginOf, sameLogin } from "./login.js";
import { settingsReplaceLogin } from "./env.js";
import { mergeSpec, specLock } from "./spec-file.js";
import type { AccountKind, AccountState, Inputs, Login } from "./types.js";

/** The result of `resolveReference`: every entry of `homes` is a reference to one home, its name or else its id. */
export interface ResolvedReference {
  homes: string[];
  /** Who is signed in at the first, null when nobody is. */
  login: Login | null;
}

/** One home as `homes` lists it (A1, A2). */
export interface Home {
  /** A managed home's id, null for the others: their name cannot change. */
  id: string | null;
  kind: Exclude<AccountKind, "custom">;
  /** A reference to it: its first name, or its id when no name leads to it. */
  name: string;
  configDir: string;
  /** All its names, sorted bytewise. */
  aliases: string[];
  login: Login | null;
  /** The login recorded with `confirmLogin`. */
  expectedLogin: Login | null;
  state: AccountState;
}

/** Options of `addAlias` and `removeAlias`. They matter on macOS only. */
export interface AliasOptions {
  /**
   * Whether to also make (or, for `removeAlias`, remove only) the link `~/.claude-<alias>` next to the alias file, for tools
   * that know only such directories. Claude Code started through it is a login of its own on macOS, so it is not made
   * unless asked for.
   */
  link?: boolean;
}

/** The result of `addAlias`, `renameAlias` and `removeAlias`: the id of the home and its names afterwards. */
export interface AliasResult {
  home: string;
  aliases: string[];
}

/** The result of `confirmLogin`. */
export interface ConfirmLoginResult {
  login: Login;
}

/**
 * `resolveReference(ref)`: what a reference means (A2). An account can be signed in at several homes, and an account
 * id alone is `REFERENCE_AMBIGUOUS` when it is signed in to several organizations here.
 */
export function resolveReference(inputs: Inputs, ref: string): Promise<ResolvedReference> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const homes = await ctx.lookup(ref);
    return { homes: homes.map((e) => e.name), login: await loginAt(ctx, await ctx.globalConfigPath((homes[0] as Entry).name)) };
  });
}

/**
 * `homes()`: every home once with all its names, also managed homes without one (A2). Default first when it is in use,
 * then by name, then by id. A directory that Claude Code has not run on is left out. When a directory that has to be
 * listed for this cannot be, that is `IO_ERROR`.
 */
export function homes(inputs: Inputs): Promise<Home[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    await ctx.requireListed(ctx.accountDirs());
    const describe = async (e: Entry): Promise<Home> => {
      const gc = await ctx.globalConfigPath(e.name);
      const ok = e.state === "ok";
      return {
        id: e.home,
        kind: ctx.kindOf(e) as Home["kind"],
        name: e.name,
        configDir: e.dir,
        aliases: ctx.aliasesOf(e),
        login: ok ? await loginAt(ctx, gc) : null,
        expectedLogin: ok ? await expectedLogin(ctx, e) : null,
        state: await ctx.shownState(e),
      };
    };
    const out: Home[] = [];
    for (const e of await ctx.allEntries()) if ((e.rep === null || e.rep === e) && (await ctx.counts(e))) out.push(await describe(e));
    for (const e of await ctx.unnamedHomes()) out.push(await describe(e));
    return out;
  });
}

// ---- aliases

export async function checkNewName(ctx: Ctx, name: string): Promise<void> {
  if (!isValidName(name)) throw new MultiAccountError("INVALID_NAME", `invalid account name: ${JSON.stringify(name)}`);
  if (name === "default" || ctx.reserved.includes(name)) throw new MultiAccountError("RESERVED_NAME", `reserved account name: ${name}`);
}

/** The entry that already has a name, null when it is free. */
async function taken(ctx: Ctx, name: string): Promise<string | null> {
  for (const p of [ctx.entryPath(name), ...(ctx.usesAliasFiles() ? [ctx.aliasFile(name)] : [])]) {
    if ((await ctx.lookAt(p)) !== null) return p;
  }
  return null;
}

export async function checkFree(ctx: Ctx, name: string): Promise<void> {
  const p = await taken(ctx, name);
  if (p !== null) throw new MultiAccountError("ACCOUNT_EXISTS", `account already exists: ${p}`, p);
}

function newHomeId(ctx: Ctx): string {
  return ctx.inputs.homeId ? ctx.inputs.homeId() : `h.${randomBytes(6).toString("hex")}`;
}

/** Creates the homes directory with its missing parents and gives the id and path of a new home in it. */
export async function newHomeDir(ctx: Ctx): Promise<{ id: string; dir: string }> {
  const homes = ctx.homesDir();
  await mkdirState(ctx, homes, ctx.P.parent(homes) ?? homes, homes);
  const id = newHomeId(ctx);
  return { id, dir: ctx.P.join(homes, id) };
}

async function writeAliasFile(ctx: Ctx, id: string, name: string): Promise<void> {
  const path = ctx.aliasFile(name);
  const dir = ctx.P.parent(path) ?? path;
  await mkdirState(ctx, dir, ctx.P.parent(dir) ?? dir, dir);
  const h = await ctx.fs.open(path, ["CREAT_EXCL_WRONLY"], 0o600).catch((e: unknown) => {
    throw inUse(e, path, name);
  });
  try {
    try {
      await h.write(encodeUtf8(`${id}\n`));
      await h.sync();
    } finally {
      await h.close();
    }
  } catch (e) {
    await ctx.fs.unlink(path).catch(() => undefined);
    throw e;
  }
}

/** Makes a new name for a managed home: a link, or a file on macOS. */
export async function writeAlias(ctx: Ctx, id: string, dir: string, name: string): Promise<void> {
  if (ctx.usesAliasFiles()) await writeAliasFile(ctx, id, name);
  else await linkEntry(ctx, dir, name);
}

/** When somebody took a name since it was looked for, it is in use. */
const inUse = (e: unknown, path: string, name: string): unknown =>
  fsCode(e) === "EEXIST" ? new MultiAccountError("ACCOUNT_EXISTS", `${JSON.stringify(name)} is in use`, path) : e;

/** Makes the link `~/.claude-<name>`. */
async function linkEntry(ctx: Ctx, dir: string, name: string): Promise<void> {
  const path = ctx.entryPath(name);
  await ctx.fs.symlink(dir, path, "dir").catch((e: unknown) => {
    throw inUse(e, path, name);
  });
}

/** `writeAlias` with, on macOS, the link beside the alias file. It makes both or none. */
async function nameHome(ctx: Ctx, id: string, dir: string, name: string, link: boolean): Promise<void> {
  await writeAlias(ctx, id, dir, name);
  if (!link) return;
  try {
    await linkEntry(ctx, dir, name);
  } catch (e) {
    await ctx.fs.unlink(ctx.aliasFile(name)).catch(() => undefined);
    throw e;
  }
}

const hasEntryLink = (ctx: Ctx, name: string): Promise<boolean> =>
  ctx.fs.lstat(ctx.entryPath(name)).then((st) => isLink(st.type), () => false);

/** Removes the link of an alias and nothing else: a real directory is never touched. */
export async function dropLink(ctx: Ctx, name: string): Promise<void> {
  const st = await ctx.lookAt(ctx.entryPath(name));
  if (st !== null && isLink(st.type)) await removeLink(ctx, ctx.entryPath(name));
}

async function dropAlias(ctx: Ctx, a: Entry): Promise<void> {
  if (a.file) {
    await ctx.fs.unlink(ctx.aliasFile(a.name)).catch((e: unknown) => {
      if (fsCode(e) !== "ENOENT") throw e;
    });
  }
  await dropLink(ctx, a.name);
}

/** The lock that every change to the aliases of a homes directory takes, null when that directory is gone. */
async function aliasLock(ctx: Ctx, home: string): Promise<string | null> {
  const up = (p: string): string => ctx.P.parent(p) ?? p;
  const dir = up(up(home));
  try {
    await ctx.fs.stat(dir);
  } catch (e) {
    if (isAbsent(e)) return null; // there is nothing to protect
    throw new MultiAccountError("IO_ERROR", `cannot look at ${dir}: ${e instanceof Error ? e.message : String(e)}`, dir);
  }
  return ctx.P.join(dir, "aliases.lock");
}

/**
 * Runs an operation on the aliases of a managed home. `plan` makes its checks and gives the id of the home, its path and
 * the change.
 */
function changeAliases(
  inputs: Inputs,
  plan: (ctx: Ctx) => Promise<{ home: string; dir: string; change: () => Promise<void> }>,
): Promise<AliasResult> {
  return locked(inputs, async (ctx) => {
    const { home, dir, change } = await plan(ctx);
    // another name may go through this one, and the result names them all
    await ctx.requireListed(ctx.nameDirs());
    return {
      lock: await aliasLock(ctx, dir),
      run: async () => {
        await change();
        return { home, aliases: await new Ctx(inputs).namesOfHome(home) };
      },
    };
  });
}

const notManaged = (name: string): MultiAccountError =>
  new MultiAccountError("HOME_NOT_MANAGED", `${name} is not a managed home: its name is its directory`);

/**
 * Whether `path` is a link to the entry of a name. Not knowing is IO_ERROR, since that link would lead nowhere
 * afterwards.
 */
async function goesThrough(ctx: Ctx, path: string, name: string): Promise<boolean> {
  const st = await ctx.lookAt(path);
  if (st === null || !isLink(st.type)) return false;
  let target: string;
  try {
    target = await ctx.fs.readlink(path);
  } catch (e) {
    if (fsCode(e) === "ENOENT") return false;
    throw new MultiAccountError("IO_ERROR", `cannot read the link ${path}: ${e instanceof Error ? e.message : String(e)}`, path);
  }
  return ctx.linkTarget(target) === ctx.entryPath(name);
}

/** Refuses to take a name away that `~/.claude` goes through. */
async function throughAlias(ctx: Ctx, name: string): Promise<void> {
  for (const e of (await ctx.accounts()).entries) {
    if (e.name === name || e.name === "default") continue;
    const link = ctx.entryPath(e.name);
    if (await goesThrough(ctx, link, name)) {
      throw new MultiAccountError("ALIAS_IN_USE", `${JSON.stringify(e.name)} links to ${JSON.stringify(name)}: remove or rename it first`, link);
    }
  }
}

async function throughSlot(ctx: Ctx, name: string): Promise<void> {
  const link = ctx.P.join(ctx.home, ".claude");
  if (await goesThrough(ctx, link, name)) {
    throw new MultiAccountError("SLOT_STATE", `~/.claude goes through ${JSON.stringify(name)}: activate it again first`, link);
  }
}

/**
 * `addAlias(ref, alias, {link})`: gives a managed home another name (A2). A home that is not managed is
 * `HOME_NOT_MANAGED`, and a name that is in use `ACCOUNT_EXISTS`. On macOS, `link` also adds the link to an alias that
 * the home already has.
 */
export function addAlias(inputs: Inputs, ref: string, alias: string, opts: AliasOptions = {}): Promise<AliasResult> {
  return guarded(() =>
    changeAliases(inputs, async (ctx) => {
      const a = await ctx.gate(ref);
      const home = a.home;
      if (home === null) throw notManaged(a.name);
      await checkNewName(ctx, alias);
      const link = opts.link === true && ctx.usesAliasFiles();
      const dir = await ctx.realDir(a);
      const change = async (): Promise<void> => {
        const have = await ctx.entry(alias);
        if (link && have?.home === home && have.file && !(await hasEntryLink(ctx, alias))) return linkEntry(ctx, dir, alias);
        await checkFree(ctx, alias);
        await nameHome(ctx, home, dir, alias, link);
      };
      return { home, dir, change };
    }),
  );
}

/**
 * `renameAlias(alias, to)`: gives an alias another name (A2). The new one is made first, so an interrupted rename leaves
 * both and never none. On macOS a link of the alias is renamed with it, which is a new login for whoever uses it. The
 * caller makes sure that nothing runs with the old link as `CLAUDE_CONFIG_DIR`.
 */
export function renameAlias(inputs: Inputs, alias: string, to: string): Promise<AliasResult> {
  return guarded(() =>
    changeAliases(inputs, async (ctx) => {
      if (!isValidName(alias)) throw new MultiAccountError("INVALID_NAME", `invalid alias: ${JSON.stringify(alias)}`);
      if (await ctx.follower(alias)) throw notManaged(alias);
      const a = await ctx.gate(alias);
      const home = a.home;
      if (home === null || a.name === "default") throw notManaged(alias);
      await checkNewName(ctx, to);
      const change = async (): Promise<void> => {
        await checkFree(ctx, to);
        await throughSlot(ctx, alias);
        await throughAlias(ctx, alias);
        const link = ctx.usesAliasFiles() && (await hasEntryLink(ctx, alias));
        await nameHome(ctx, home, a.dir, to, link);
        await dropAlias(ctx, a);
      };
      return { home, dir: a.dir, change };
    }),
  );
}

/**
 * `removeAlias(alias, {link})`: takes a name away from a managed home, never the home (A2). The last name of a home that
 * exists is `LAST_ALIAS`. A name whose home is gone can be removed. With `link` (macOS) only the link goes.
 */
export function removeAlias(inputs: Inputs, alias: string, opts: AliasOptions = {}): Promise<AliasResult> {
  return guarded(() =>
    changeAliases(inputs, async (ctx) => {
      if (!isValidName(alias)) throw new MultiAccountError("INVALID_NAME", `invalid alias: ${JSON.stringify(alias)}`);
      if (await ctx.follower(alias)) throw notManaged(alias);
      const a = await ctx.entry(alias);
      if (!a || a.home === null || a.state === "unreadable") {
        await ctx.gate(alias);
        throw notManaged(alias);
      }
      const home = a.home;
      if (a.name === "default") throw notManaged(alias);
      const change = async (): Promise<void> => {
        await throughSlot(ctx, alias);
        await throughAlias(ctx, alias);
        if (opts.link === true && a.file) return dropLink(ctx, alias);
        if (a.state === "ok" && (await ctx.namesOfHome(home)).length < 2) {
          throw new MultiAccountError("LAST_ALIAS", `${JSON.stringify(alias)} is the only name of its home`);
        }
        return dropAlias(ctx, a);
      };
      return { home, dir: a.dir, change };
    }),
  );
}

// ---- the login a home is meant for (A3)

/** What a home's recorded login says about the current one. */
export type LoginCheck = "fine" | "unclear" | "other" | "spec-invalid";

/** The login recorded with `confirmLogin`, null when none or the spec file is invalid. */
export async function expectedLogin(ctx: Ctx, e: Entry): Promise<Login | null> {
  const spec = await ctx.specFor(e);
  return spec.status === "ok" ? loginOf(spec.data["login"]) : null;
}

/**
 * Compares the login a home is meant for with the one in the global config `gc`. Nothing recorded, signed out and
 * replaced by settings are all fine: no other account is billed. An invalid spec file is not: which login it recorded
 * is not known.
 */
export async function checkLogin(ctx: Ctx, e: Entry, gc: string): Promise<LoginCheck> {
  if ((await ctx.specFor(e)).status === "invalid") return "spec-invalid";
  const want = await expectedLogin(ctx, e);
  if (want === null || (await settingsReplaceLogin(ctx, e.dir))) return "fine";
  const d = await ctx.readJson(gc);
  if (!isObject(d)) {
    const missing = await ctx.fs.stat(gc).then(() => false, (err) => ["ENOENT", "ENOTDIR"].includes(fsCode(err) ?? ""));
    return missing ? "fine" : "unclear";
  }
  const have = loginOf(d["oauthAccount"]);
  return have !== null && !sameLogin(have, want) ? "other" : "fine";
}

/** Whether a marker or a claim would not start a home: another login than it is meant for, or an invalid spec file. */
export async function refused(ctx: Ctx, e: Entry): Promise<boolean> {
  const check = await checkLogin(ctx, e, await ctx.globalConfigPath(e.name));
  return check === "other" || check === "spec-invalid";
}

/**
 * `confirmLogin(ref)`: records who is signed in at a home as the login it is meant for, in its spec file (A3). A claim or
 * marker then refuses the home when someone else is signed in (`LOGIN_MISMATCH`). `LOGIN_UNKNOWN` when nobody is signed
 * in or the global config cannot be read.
 */
export function confirmLogin(inputs: Inputs, ref: string): Promise<ConfirmLoginResult> {
  return guarded(() =>
    locked(inputs, async (ctx) => {
      const a = await ctx.gate(ref);
      const gc = await ctx.globalConfigPath(a.name);
      const login = await loginAt(ctx, gc);
      if (login === null) throw new MultiAccountError("LOGIN_UNKNOWN", `nobody is signed in to ${JSON.stringify(a.name)}`, gc);
      return {
        lock: specLock(ctx, a),
        run: async () => {
          await mergeSpec(ctx, a, { login: { accountUuid: login.accountUuid, organizationUuid: login.organizationUuid } });
          return { login };
        },
      };
    }),
  );
}
