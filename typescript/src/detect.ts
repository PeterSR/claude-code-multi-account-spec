import { byteCompare, fold } from "./bytes.js";
import { Ctx, isValidName } from "./ctx.js";
import type { Entry } from "./ctx.js";
import { envDelta, keptDelta, launchDelta, readSettings, settingsText, stillOverriddenBy } from "./env.js";
import { guarded, MultiAccountError, sortWarnings } from "./errors.js";
import type { Warning } from "./errors.js";
import { fsCode, identityKey } from "./fs.js";
import { loginAt } from "./login.js";
import { mapping } from "./resolve.js";
import type {
  AccountOfDirectory,
  Detected,
  DetectedAccount,
  DetectOptions,
  Inputs,
  LaunchEnv,
  NamedAccount,
  UnavailableAccount,
} from "./types.js";

/**
 * Describing accounts (A2 Detect). One instance serves one operation: what `CLAUDE_CONFIG_DIR` means is looked up
 * once.
 */
export class Describer {
  private via: Promise<string> | undefined;

  constructor(
    readonly ctx: Ctx,
    public logins: boolean,
  ) {}

  private get configDirVar(): string {
    return this.ctx.env["CLAUDE_CONFIG_DIR"] ?? "";
  }

  /** Whether a `CLAUDE_CONFIG_DIR` leads to a directory, also one that cannot be looked at. */
  private async namesDir(v: string): Promise<boolean> {
    if (!this.ctx.P.isAbsolute(v)) return false;
    try {
      return (await this.ctx.fs.stat(v)).type === "dir";
    } catch (e) {
      const c = fsCode(e);
      return c !== "ENOENT" && c !== "ENOTDIR" && c !== "ELOOP";
    }
  }

  /**
   * The value of `CLAUDE_CONFIG_DIR` when it means `~/.claude`, as in a development container, else empty. Claude Code
   * then has its global config inside that directory. In a managed slot both are one file.
   */
  private defaultVia(): Promise<string> {
    this.via ??= (async () => {
      const v = this.configDirVar;
      if (v === "" || !(await this.namesDir(v))) return "";
      return (await mapping(this.ctx, v)).account === "default" && !(await this.ctx.slotManaged()) ? v : "";
    })();
    return this.via;
  }

  private async loginUnlessLeftOut(globalConfig: string): Promise<DetectedAccount["login"]> {
    return this.logins ? loginAt(this.ctx, globalConfig) : null;
  }

  /** What a person calls an account: its name, else its directory, with `~` for the home directory. */
  private label(name: string | null, dir: string): string {
    if (name !== null) return name;
    const { P, fs } = this.ctx;
    const [d, home] = [P.normalize(dir), P.normalize(this.ctx.home)];
    const [a, b] = fs.caseInsensitive ? [fold(d), fold(home)] : [d, home];
    const stem = (s: string): string => (s.endsWith(P.sep) ? s.slice(0, -P.sep.length) : s);
    if (a === b) return "~";
    return a.startsWith(stem(b) + P.sep) ? `~${d.slice(stem(home).length)}` : d;
  }

  /** Where the transcripts of a config directory are. Several can share one by a link. */
  private projectsDir(configDir: string): Promise<string> {
    return this.ctx.key(this.ctx.P.join(configDir, "projects"));
  }

  /** What replaces the login of an account that is started with its `launchEnv`, null without logins. */
  private async stillOverriddenBy(configDir: string): Promise<string[] | null> {
    return this.logins ? stillOverriddenBy(this.ctx, configDir) : null;
  }

  private async describe(e: Entry, configDir: string, globalConfig: string, launchEnv: LaunchEnv): Promise<DetectedAccount> {
    return {
      name: e.name,
      label: this.label(e.name, configDir),
      home: e.home,
      kind: this.ctx.kindOf(e),
      aliases: this.ctx.aliasesOf(e),
      configDir,
      projectsDir: await this.projectsDir(configDir),
      globalConfig,
      login: await this.loginUnlessLeftOut(globalConfig),
      launchEnv,
      overriddenBy: await this.stillOverriddenBy(configDir),
      key: await this.ctx.key(configDir),
    };
  }

  /** A directory that no name leads to. */
  async custom(dir: string): Promise<DetectedAccount> {
    const globalConfig = await this.ctx.globalConfigForHome(dir);
    return {
      name: null,
      label: this.label(null, dir),
      home: null,
      kind: "custom",
      aliases: [],
      configDir: dir,
      projectsDir: await this.projectsDir(dir),
      globalConfig,
      login: await this.loginUnlessLeftOut(globalConfig),
      launchEnv: launchDelta(this.ctx, null, dir),
      overriddenBy: await this.stillOverriddenBy(dir),
      key: await this.ctx.key(dir),
    };
  }

  /** Describes an account by its own directory. */
  async detected(e: Entry): Promise<DetectedAccount> {
    const { ctx } = this;
    const isDefault = e.name === "default" || ctx.leadsToDefault(e);
    const via = isDefault ? await this.defaultVia() : "";
    if (via !== "") {
      return this.describe(e, e.dir, await ctx.globalConfigForHome(via), await keptDelta(ctx, "default", via));
    }
    if ((e.name === "default" && (e.home === null || !(await ctx.slotManaged()))) || (await ctx.usesDefaultConfig(e))) {
      return this.asDefault(e);
    }
    const dir = await ctx.realDir(e);
    return this.describe(e, dir, await ctx.globalConfigForHome(dir), launchDelta(ctx, e.name, dir));
  }

  /** An account as plain claude uses it. */
  private async asDefault(e: Entry): Promise<DetectedAccount> {
    const { ctx } = this;
    return this.describe(e, e.dir, await ctx.ownGlobalConfigPath("default"), await envDelta(ctx, "default"));
  }

  /**
   * What `claude` runs on when `CLAUDE_CONFIG_DIR` is not set. The account in a managed slot is given by its own path,
   * so that a later switch does not change it.
   */
  async plainClaude(): Promise<DetectedAccount> {
    const d = (await this.ctx.entry("default")) as Entry;
    const e = d.rep ?? d;
    if (await this.ctx.slotManaged()) return this.detected(e);
    const configDir = this.ctx.defaultHome();
    return { ...(await this.asDefault(e)), configDir, projectsDir: await this.projectsDir(configDir) };
  }

  /** `plainClaude`, null when `default` is not used. */
  async plainDefault(): Promise<DetectedAccount | null> {
    const { ctx } = this;
    const def = (await ctx.entry("default")) as Entry;
    return (await ctx.counts(def)) && (def.state !== "dangling" || (await ctx.hasHomeConfig())) ? this.plainClaude() : null;
  }

  /**
   * The directories `~/.claude-<x>` whose `x` is not a name but that Claude Code has run on. Those that only have upper
   * case letters too many can be used as they are; for the others, most often copies, there is a warning.
   */
  async otherEntries(): Promise<{ usable: Entry[]; unusable: Warning[] }> {
    const { ctx } = this;
    const { fs, P } = ctx;
    const seen = new Set<string>();
    const identity = (dir: string): Promise<string | null> => fs.stat(dir).then(identityKey, () => null);
    for (const e of [...(await ctx.accounts()).entries, ...(await ctx.unnamedHomes())]) {
      if (e.state !== "ok") continue;
      const i = await identity(e.dir);
      if (i !== null) seen.add(i);
    }
    const usable: Entry[] = [];
    const unusable: Warning[] = [];
    for (const n of await ctx.listDir(ctx.home)) {
      if (!n.startsWith(".claude-")) continue;
      const x = n.slice(".claude-".length);
      if (isValidName(x) && x !== "default") continue;
      const dir = P.join(ctx.home, n);
      const { state, isDir } = await ctx.entryState(dir);
      if (state === "ok") {
        if (!isDir || !(await ctx.hasEvidence(dir))) continue;
        const i = await identity(dir);
        if (i !== null && seen.has(i)) continue;
      }
      try {
        await fs.lstat(dir);
      } catch (e) {
        if (fsCode(e) === "ENOENT") continue; // it has just been removed
      }
      if (!isValidName(fold(x))) {
        if (state === "ok") {
          unusable.push({ code: "NAME_NOT_USABLE", message: "Claude Code has run on this directory, but its name cannot be the name of an account", path: dir });
        }
        continue;
      }
      if (state === "ok") {
        const i = await identity(dir);
        if (i !== null) seen.add(i);
      }
      usable.push({ name: "", dir, state, home: null, file: false, ident: null, aliasOf: null, group: null, rep: null });
    }
    return { usable, unusable };
  }

  /** The result of `detect`. `seen` is false when nothing was found for certain. */
  async survey(): Promise<{ detected: Detected; seen: boolean }> {
    const { ctx } = this;
    const accounts: DetectedAccount[] = [];
    const unavailable: UnavailableAccount[] = [];
    let seen = false;
    const isThere = (p: string): Promise<boolean> => ctx.fs.lstat(p).then(() => true, () => false);
    const cannot = async (e: Entry, kind: UnavailableAccount["kind"], name: string | null): Promise<void> => {
      // never `ok`: what is dangling is not there
      const state = (await ctx.shownState(e)) as UnavailableAccount["state"];
      unavailable.push({ name, label: this.label(name, e.dir), home: e.home, kind, configDir: e.dir, state, key: await ctx.key(e.dir) });
      seen ||= e.name !== "default" || (await isThere(e.dir));
    };
    for (const e of await ctx.counted()) accounts.push(await this.detected(e));
    const d = await ctx.accounts();
    for (const e of await ctx.allEntries()) if (e.state !== "ok") await cannot(e, ctx.kindOf(e), e.name);
    for (const e of await ctx.unnamedHomes()) {
      if (e.state === "ok") accounts.push(await this.detected(e));
      else await cannot(e, "managed", e.name);
    }
    let warnings: Warning[] = [...(await ctx.listingWarnings(ctx.accountDirs())), ...notADirectory(d.notADirectory)];
    const { usable, unusable } = await this.otherEntries();
    for (const e of usable) {
      if (e.state === "ok") accounts.push(await this.custom(e.dir));
      else await cannot(e, "custom", null);
    }
    warnings.push(...unusable);
    const current = await this.current(accounts, unavailable, warnings);
    const listed = new Set<string>();
    const identity = (dir: string): Promise<string | null> => ctx.fs.stat(dir).then(identityKey, () => null);
    for (const a of accounts) {
      const i = await identity(a.configDir);
      if (i !== null) listed.add(i);
    }
    const kept: Warning[] = [];
    for (const w of warnings) {
      if (w.code === "NAME_NOT_USABLE" && listed.has((await identity(w.path as string)) ?? "")) continue;
      kept.push(w);
    }
    warnings = kept;
    if (this.logins) for (const a of accounts) warnings.push(...(await redirectWarnings(this.ctx, a.configDir)));
    sortWarnings(warnings);
    const complete =
      unavailable.length === 0 &&
      (await ctx.unlisted(ctx.accountDirs())).length === 0 &&
      !warnings.some((w) => w.code === "CONFIG_DIR_MISSING");
    seen ||= accounts.length > 0 || (current !== null && (await isThere(current.configDir)));
    const fallback = (await this.defaultVia()) !== "" ? current : await this.plainDefault();
    return { detected: { accounts, current, default: fallback, unavailable, complete, warnings }, seen };
  }

  /** The account this process runs on, by `CLAUDE_CONFIG_DIR` alone. It adds itself to the lists when it is in neither. */
  private async current(
    accounts: DetectedAccount[],
    unavailable: UnavailableAccount[],
    warnings: Warning[],
  ): Promise<DetectedAccount | null> {
    const { ctx } = this;
    const v = this.configDirVar;
    if (v === "") return this.plainDefault();
    if (!(await this.namesDir(v))) {
      warnings.push({ code: "CONFIG_DIR_MISSING", message: "CLAUDE_CONFIG_DIR does not name a directory that is there", path: v });
      return null;
    }
    const c = await this.custom(v);
    const mapped = (await mapping(ctx, v)).account;
    let entry: Entry | undefined;
    if (mapped !== null) {
      entry = await ctx.entry(mapped);
      if (mapped === "default") entry = entry?.rep ?? entry;
      const e = entry as Entry;
      Object.assign(c, { name: e.name, home: e.home, kind: ctx.kindOf(e), aliases: ctx.aliasesOf(e), launchEnv: await keptDelta(ctx, mapped, v) });
      c.label = this.label(c.name, v);
    }
    // the key of the account that v means, which can be another spelling of its directory than v
    const key = entry ? await ctx.key((entry.rep ?? entry).dir) : c.key;
    for (const a of accounts) {
      if (a.key !== c.key && a.key !== key && !(await ctx.sameDir(a.configDir, v))) continue;
      [c.key, c.label] = [a.key, a.label];
      if (mapped === null) Object.assign(c, { name: a.name, home: a.home, kind: a.kind, aliases: [...a.aliases] });
      return c;
    }
    let u = await unavailableAt(ctx, unavailable, c.key, true);
    if (!u.found) u = await unavailableAt(ctx, unavailable, key, true);
    // one that is not ok is not mapped to, so it is looked for under the NFC form of v, which Claude Code reads
    if (!u.found && mapped === null) {
      const nfc = await unavailableAt(ctx, unavailable, await ctx.key(ctx.P.normalize(v).normalize("NFC")), true);
      if (nfc.found && nfc.found.name !== null) u = nfc;
    }
    if (u.found) {
      const f = u.found;
      [c.key, c.label] = [f.key, f.label];
      if (mapped === null) Object.assign(c, { name: f.name, home: f.home, kind: f.kind, aliases: u.aliases });
      return c;
    }
    const reachable = await ctx.fs.stat(v).then(() => true, () => false);
    if (!reachable || (await ctx.closed(v))) {
      unavailable.push({ name: c.name, label: c.label, home: c.home, kind: c.kind, configDir: v, state: "unreadable", key: c.key });
    } else if (entry) {
      const listed = await this.detected(entry.rep ?? entry);
      c.label = listed.label;
      accounts.push(listed);
    } else {
      accounts.push({ ...c });
    }
    return c;
  }

  /** `detect` without logins, and without an error for what it does not find. */
  async detectQuick(): Promise<Detected> {
    const wanted = this.logins;
    this.logins = false;
    const { detected } = await this.survey();
    this.logins = wanted;
    return detected;
  }

  /** Fills in the state of the directory. */
  async stated(account: DetectedAccount): Promise<AccountOfDirectory> {
    return { ...account, state: await this.ctx.directoryState(account.configDir) };
  }

  /** The account of a directory (A2 `accountAt`), given what `detect` says. */
  async accountAt(dir: string, d: Detected): Promise<DetectedAccount> {
    const { ctx } = this;
    const { at: key, sure } = await ctx.follow(dir); // when it is not sure, another account can have the same key
    for (const a of d.accounts) {
      if ((sure && a.key === key) || (await ctx.sameDir(a.configDir, dir))) {
        // `d` can have been made with or without these
        return { ...a, login: await this.loginUnlessLeftOut(a.globalConfig), overriddenBy: await this.stillOverriddenBy(a.configDir) };
      }
    }
    // an account that is not listed: it has not been used yet, or cannot be looked into
    const m = (await mapping(ctx, dir)).account;
    if (m !== null) {
      const e = (await ctx.entry(m)) as Entry;
      return this.detected(e.rep ?? e);
    }
    const { found: u, aliases } = await unavailableAt(ctx, d.unavailable, key, sure);
    const { at: def, sure: sureDef } = await ctx.follow(ctx.defaultHome());
    if (u && u.name !== "default") {
      return { ...(await this.custom(u.configDir)), name: u.name, label: u.label, home: u.home, kind: u.kind, aliases };
    }
    if (u || (sure === sureDef && (key === def || (ctx.fs.caseInsensitive && fold(key) === fold(def))))) {
      return this.detected((await ctx.entry("default")) as Entry);
    }
    return this.custom(dir);
  }
}

/**
 * What is known about a directory that cannot be looked into, with all its names. `default` represents it only when
 * there is no other.
 */
async function unavailableAt(
  ctx: Ctx,
  list: readonly UnavailableAccount[],
  key: string,
  sure: boolean,
): Promise<{ found: UnavailableAccount | undefined; aliases: string[] }> {
  let found: UnavailableAccount | undefined;
  let best = 0;
  const aliases: string[] = [];
  for (const a of list) {
    // a key that is not sure can be that of another one
    if (a.key !== key || (await ctx.follow(a.configDir)).sure !== sure) continue;
    // a name that follows ~/.claude never describes the directory, and one in conflict means two
    let rank = 4;
    if (a.name !== null && (await ctx.follower(a.name))) rank = 0;
    else if (a.state === "conflict") rank = 1;
    else if (a.name === null) rank = 2;
    else if (a.name === "default") rank = 3;
    if (rank > best) [best, found] = [rank, a];
    if (a.name !== null && a.name !== a.home) aliases.push(a.name);
  }
  return { found, aliases: aliases.sort(byteCompare) };
}

export function notADirectory(paths: readonly string[]): Warning[] {
  return paths.map((path) => ({ code: "NOT_A_DIRECTORY" as const, message: `${path} is not a directory`, path }));
}

/** Says that the settings of an account set `CLAUDE_CONFIG_DIR`, so that its sessions are elsewhere (A1). */
export async function redirectWarnings(ctx: Ctx, configDir: string): Promise<Warning[]> {
  const { settingsEnv } = await readSettings(ctx, configDir);
  if (!Object.hasOwn(settingsEnv, "CLAUDE_CONFIG_DIR")) return [];
  const value = settingsEnv["CLAUDE_CONFIG_DIR"];
  const to = settingsText(value);
  if (to === "" || (ctx.P.isAbsolute(to) && (await ctx.key(to)) === (await ctx.key(configDir)))) return [];
  const where = typeof value === "string" ? `in ${value}` : "somewhere else";
  return [
    {
      code: "CONFIG_DIR_REDIRECTED",
      message: `the settings of this account set CLAUDE_CONFIG_DIR, so its sessions are ${where}`,
      path: ctx.P.join(configDir, "settings.json"),
      ...(typeof value === "string" ? { target: value } : {}),
    },
  ];
}

/** An error for an account whose settings send its sessions elsewhere. */
export async function staysHere(ctx: Ctx, a: DetectedAccount): Promise<void> {
  const [away] = await redirectWarnings(ctx, a.configDir);
  if (away) throw new MultiAccountError("CONFIG_DIR_REDIRECTED", `${a.label}: ${away.message} (${away.path})`, away.path, away.target);
}

/**
 * `detect({logins})` (A2): the Claude Code accounts on this machine, one or several, and the one this process runs on.
 * A machine where Claude Code has not been used gives `CLAUDE_NOT_FOUND`. Where not everything can be listed it gives
 * what it finds, with `complete` false and the warning `LISTING_FAILED`, and only when that is nothing, `IO_ERROR`.
 */
export function detect(inputs: Inputs, opts: DetectOptions = {}): Promise<Detected> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const { detected, seen } = await new Describer(ctx, opts.logins !== false).survey();
    if (!seen) {
      await ctx.requireListed(ctx.accountDirs());
      if (detected.unavailable.length === 0) {
        const v = inputs.env["CLAUDE_CONFIG_DIR"];
        const also = v ? `, and CLAUDE_CONFIG_DIR, ${JSON.stringify(v)}, is no directory` : "";
        throw new MultiAccountError(
          "CLAUDE_NOT_FOUND",
          `Claude Code has not been used here: there is no ~/.claude and no other account${also}`,
          ctx.defaultHome(),
        );
      }
    }
    return detected;
  });
}

function requireAbsolute(ctx: Ctx, dir: string): void {
  if (typeof dir !== "string" || !ctx.P.isAbsolute(dir)) {
    throw new MultiAccountError("INVALID_ENTRY", `the directory must be an absolute path, got ${JSON.stringify(dir)}`);
  }
}

/**
 * `accountAt(dir, {logins})` (A2): the account of a directory, for a program that has stored a path. It is what `detect`
 * gives for that directory, under whichever path, and else a custom one whose `launchEnv` starts Claude Code on the path
 * as given. The directory can be missing. `INVALID_ENTRY` for a path that is not absolute. It looks for all accounts
 * each time: for many paths, compare `configDirKey` with the keys of `detect` first. It takes any path for a config
 * directory: for a transcript or another file in one, use `accountOfFile`.
 */
export function accountAt(inputs: Inputs, dir: string, opts: DetectOptions = {}): Promise<AccountOfDirectory> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    requireAbsolute(ctx, dir);
    const describer = new Describer(ctx, opts.logins !== false);
    return describer.stated(await describer.accountAt(dir, await describer.detectQuick()));
  });
}

/** `configDirKey(dir)` (A2 Keys): what to store data about a config directory under. The directory can be missing. */
export function configDirKey(inputs: Inputs, dir: string): Promise<string> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    requireAbsolute(ctx, dir);
    return ctx.key(dir);
  });
}

/** The entries that references mean, each directory once. One that cannot be reached is an error (B1). */
export async function chosen(ctx: Ctx, refs: readonly string[]): Promise<Entry[]> {
  const out = new Set<Entry>();
  // a login means the one the account object shows, which follows the environment where an operation by name does not
  const describer = new Describer(ctx, true);
  const shown = async (e: Entry): Promise<DetectedAccount["login"]> => (await describer.detected(e)).login;
  for (const ref of refs) {
    for (const e of await ctx.lookup(ref, null, shown)) {
      // only default gets this far
      if (e.state !== "ok") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `account ${e.name} is ${await ctx.shownState(e)}: ${e.dir}`, e.dir);
      out.add(e.rep ?? e);
    }
  }
  return [...out];
}

/**
 * `selectAccounts(names, {logins})` (B1): the accounts a tool should look in, each directory once, as `detect` describes
 * them. Without `names` it is every account that is in use, has a name and can be read, `default` first, then by name,
 * and `IO_ERROR` when which there are cannot be found out. A managed directory without a name is only in `detect`, which
 * is the one to use for everything on this machine. Otherwise it is the references given, in that order. One
 * that does not exist is an error, never skipped. An alias is given under the name of its group's representative.
 */
export function selectAccounts(inputs: Inputs, names?: readonly string[] | null, opts: DetectOptions = {}): Promise<NamedAccount[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    if (names == null) await ctx.requireListed(ctx.nameDirs());
    const entries = names == null ? await ctx.counted() : await chosen(ctx, names);
    const describer = new Describer(ctx, opts.logins !== false);
    const out: NamedAccount[] = [];
    // every one of them was found by a name
    for (const e of entries) out.push((await describer.detected(e)) as NamedAccount);
    return out;
  });
}
