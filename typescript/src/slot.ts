import { locked, removeLink, slotLock } from "./atomic.js";
import { Ctx, isValidName, validReference } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { fsCode, isLink } from "./fs.js";
import { checkNewName, checkFree, dropLink, newHomeDir, writeAlias } from "./homes.js";
import { notInUse } from "./sessions.js";
import type { Inputs } from "./types.js";

export type SlotState = "unmanaged" | "managed" | "broken" | "unsupported";

/** Result of `slot`, `adopt` and `activate`. `name` is set only when managed: the first alias of the home, or its id. */
export interface SlotInfo {
  state: SlotState;
  name: string | null;
  /** The id of the managed home in the slot, null for another. */
  home: string | null;
}

/** Options of `adopt` and `activate`. `force` overrides sessions of unknown state, never live ones. */
export interface SlotOptions {
  force?: boolean;
  /**
   * Pids whose session records the live-session check skips. The caller asserts that those processes run with
   * `CLAUDE_CONFIG_DIR` set to an account directory, or otherwise do not follow the slot, such as a helper that only
   * receives messages and keeps a session record for that.
   */
  exemptPids?: readonly number[];
}

const info = (state: SlotState, name: string | null = null, home: string | null = null): SlotInfo => ({ state, name, home });

async function lstatOrNull(ctx: Ctx, p: string): Promise<Awaited<ReturnType<Ctx["fs"]["lstat"]>> | null> {
  try {
    return await ctx.fs.lstat(p);
  } catch (e) {
    const c = fsCode(e);
    if (c === "ENOENT" || c === "ENOTDIR") return null;
    throw e;
  }
}

export async function slotState(ctx: Ctx): Promise<SlotInfo> {
  const { P, fs, inputs } = ctx;
  const L = P.join(ctx.home, ".claude");
  const J = P.join(ctx.home, ".claude.json");
  if (inputs.platform === "darwin") return info("unsupported");
  if (inputs.platform === "win32" && ((await ctx.credentialManagerInUse(J)) || inputs.canCreateSymlinks === false)) {
    return info("unsupported");
  }
  let l;
  try {
    l = await fs.lstat(L);
  } catch (e) {
    const c = fsCode(e);
    return c === "ENOENT" || c === "ENOTDIR" ? info("unmanaged") : info("broken");
  }
  if (l.type === "dir") return info("unmanaged");
  if (!isLink(l.type)) return info("broken");
  try {
    const t = ctx.linkTarget(await fs.readlink(L));
    let name = t.slice(P.join(ctx.home, ".claude-").length);
    const id = ctx.managedHome(t);
    if (id !== null) {
      // straight to a managed home, so that a new name for it changes nothing here
      name = await ctx.firstName(id);
      if (name === id && (await ctx.dirState(t)) === "ok") await ctx.extra(id, t);
    } else if (!t.startsWith(P.join(ctx.home, ".claude-")) || !isValidName(name) || name === "default" || P.join(ctx.home, `.claude-${name}`) !== t) {
      return info("broken");
    }
    if ((await fs.stat(t)).type !== "dir") return info("broken");
    const jl = await fs.lstat(J);
    if (jl.type !== "symlink") return info("broken");
    const jt = ctx.linkTarget(await fs.readlink(J));
    if (jt !== P.join(t, ".claude.json")) return info("broken");
    const inner = await lstatOrNull(ctx, jt).catch(() => ({ type: "device" as const }));
    if (inner !== null && inner.type !== "file") return info("broken");
    const cred = await lstatOrNull(ctx, P.join(t, ".credentials.json")).catch(() => null);
    if (cred !== null && isLink(cred.type)) return info("broken");
    return info("managed", name, (await ctx.entry(name))?.home ?? null);
  } catch {
    return info("broken");
  }
}

/** `slot()`: state of the `~/.claude` link pair (B7). `unsupported` takes precedence. */
export function slot(inputs: Inputs): Promise<SlotInfo> {
  return guarded(() => slotState(new Ctx(inputs)));
}

function requireSlotName(name: unknown): asserts name is string {
  if (typeof name !== "string" || !validReference(name) || name === "default") {
    throw new MultiAccountError("INVALID_NAME", `adopt and activate take a named account: ${JSON.stringify(name)}`);
  }
}

/** Proves links can be created here before anything is moved (a file symlink needs a privilege on Windows). */
async function probeLinks(ctx: Ctx): Promise<void> {
  const probe = ctx.P.join(ctx.home, `.claude-link-probe.tmp.${ctx.tempId()}`);
  try {
    await ctx.fs.symlink(ctx.P.join(ctx.home, ".claude.json"), probe, "file");
  } catch {
    // On Windows this is the missing symlink privilege; elsewhere links should always work, so it is a real error.
    if (ctx.inputs.platform === "win32") throw new MultiAccountError("SLOT_UNSUPPORTED", "this process cannot create file symlinks");
    throw new MultiAccountError("IO_ERROR", "cannot create a symlink in the home directory", ctx.home);
  }
  await removeLink(ctx, probe);
}

/**
 * `adopt(name, {force})`: turns an unmanaged slot into a managed one (B7): moves `~/.claude` to a new managed home
 * (or creates one when `~/.claude` does not exist) and `~/.claude.json` into it, then makes `name` its alias and creates both links. Runs under the slot lock, refuses
 * while a session is live, verifies links can be created first and rolls back if a step fails. Returns the
 * recomputed `slot()`.
 */
export function adopt(inputs: Inputs, name: string, opts: SlotOptions = {}): Promise<SlotInfo> {
  return guarded(() =>
    locked(inputs, async (ctx) => {
      const had = await adoptable(ctx, name);
      const run = async (): Promise<SlotInfo> => {
        await notInUse(ctx, await ctx.configHome("default"), opts.force === true, opts.exemptPids ?? []);
        await probeLinks(ctx);
        await adoptInto(ctx, name, had);
        return slotState(new Ctx(inputs)); // discovery again: the slot may have changed what it finds
      };
      return { lock: slotLock(ctx), run };
    }, slotLockUnless),
  );
}

/** Errors of a first look that would be the same at any other moment. */
const LASTING: readonly string[] = ["SLOT_UNSUPPORTED", "INVALID_NAME", "RESERVED_NAME"];

/** Any other failed first look of `adopt` or `activate` is not believed until the slot lock is held. */
const slotLockUnless = (ctx: Ctx, error: unknown): string | null =>
  error instanceof MultiAccountError && LASTING.includes(error.code) ? null : slotLock(ctx);

/** Which of `~/.claude` and `~/.claude.json` are there. */
interface SlotHas {
  dir: boolean;
  config: boolean;
}

/** The checks of `adopt`. */
async function adoptable(ctx: Ctx, name: string): Promise<SlotHas> {
  const { P } = ctx;
  if ((await slotState(ctx)).state === "unsupported") throw new MultiAccountError("SLOT_UNSUPPORTED", "slot is unsupported here");
  requireSlotName(name);
  await checkNewName(ctx, name);
  if ((await slotState(ctx)).state !== "unmanaged") throw new MultiAccountError("SLOT_STATE", "the slot is not unmanaged");
  await checkFree(ctx, name);
  const L = P.join(ctx.home, ".claude");
  const J = P.join(ctx.home, ".claude.json");
  const haveL = (await lstatOrNull(ctx, L)) !== null;
  const jn = await lstatOrNull(ctx, J);
  const innerPath = P.join(L, ".claude.json");
  const inner = haveL ? await lstatOrNull(ctx, innerPath) : null;
  if (jn !== null && inner !== null) {
    throw new MultiAccountError("SLOT_CONFLICT", "both ~/.claude.json and ~/.claude/.claude.json exist", innerPath);
  }
  if (jn !== null && jn.type !== "file") throw new MultiAccountError("SLOT_TARGET_INVALID", "~/.claude.json is not a regular file", J);
  if (jn === null && inner !== null && inner.type !== "file") {
    throw new MultiAccountError("SLOT_TARGET_INVALID", "~/.claude/.claude.json is not a regular file", innerPath);
  }
  const credPath = P.join(L, ".credentials.json");
  const cred = haveL ? await lstatOrNull(ctx, credPath) : null;
  if (cred !== null && isLink(cred.type)) {
    throw new MultiAccountError("SLOT_TARGET_INVALID", "~/.claude/.credentials.json is a link", credPath);
  }
  return { dir: haveL, config: jn !== null };
}

/** Undoes a rename, never over what somebody has made there in the meantime. */
async function renameBack(ctx: Ctx, from: string, to: string): Promise<boolean> {
  try {
    if ((await ctx.lookAt(to)) !== null) return false;
    await ctx.fs.rename(from, to);
    return true;
  } catch {
    return false;
  }
}

async function linksTo(ctx: Ctx, path: string, target: string): Promise<boolean> {
  return ctx.fs.readlink(path).then(
    (t) => ctx.linkTarget(t) === target,
    () => false,
  );
}

const message = (e: unknown): string => (e instanceof Error ? e.message : String(e));

/** Makes the changes of `adopt`, or none. When something cannot go back, the error says where it is. */
async function adoptInto(ctx: Ctx, name: string, had: SlotHas): Promise<void> {
  const { P, fs } = ctx;
  const L = P.join(ctx.home, ".claude");
  const J = P.join(ctx.home, ".claude.json");
  const { id, dir: A } = await newHomeDir(ctx);
  let AJ = P.join(A, ".claude.json");
  let [configMoved, named, linked] = [false, false, false];
  const fail = async (cause: unknown): Promise<unknown> => {
    // a link that was made here, unless something else has taken its place
    if (linked && (await linksTo(ctx, L, A))) await removeLink(ctx, L).catch(() => undefined);
    if (named) await dropLink(ctx, name).catch(() => undefined);
    const configBack = !configMoved || (await renameBack(ctx, AJ, J));
    const paths: string[] = [];
    const left: string[] = [];
    if (!had.dir) await fs.rmdir(A).catch(() => undefined); // fails when it is not empty
    else if (await renameBack(ctx, A, L)) AJ = P.join(L, ".claude.json");
    else {
      paths.push(A);
      left.push(`${L} is now ${A}`);
    }
    if (!configBack) {
      paths.push(AJ);
      left.push(`${J} is now ${AJ}`);
    }
    const [first] = paths;
    if (first === undefined) return cause;
    return new MultiAccountError("IO_ERROR", `${left.join(" and ")}, and could not be put back: ${message(cause)}`, first);
  };
  if (had.dir) await fs.rename(L, A);
  else await fs.mkdir(A, 0o700);
  const changed = (): MultiAccountError => new MultiAccountError("SLOT_STATE", "the slot was changed by somebody else");
  const linkAt = (target: string, path: string, kind: "file" | "dir"): Promise<void> =>
    fs.symlink(target, path, kind).catch((e: unknown) => {
      throw fsCode(e) === "EEXIST" ? changed() : e;
    });
  try {
    // What was moved must be what was looked at. When this process stood still for longer than its lock lasts, both can
    // be links into the home that somebody else has made meanwhile, and moving the second would replace the real file there.
    const moved = await fs.lstat(A).catch(() => null);
    if (moved?.type !== "dir") throw changed();
    if (had.config) {
      if ((await ctx.lookAt(AJ)) !== null) {
        const inner = P.join(L, ".claude.json");
        throw new MultiAccountError("SLOT_CONFLICT", `both ${J} and ${inner} exist`, inner);
      }
      const still = await fs.lstat(J).catch(() => null);
      if (still?.type !== "file") throw changed();
      await fs.rename(J, AJ);
      configMoved = true;
    }
    await writeAlias(ctx, id, A, name);
    named = true;
    await linkAt(A, L, "dir");
    linked = true;
    await linkAt(AJ, J, "file");
  } catch (e) {
    throw await fail(e);
  }
}

/**
 * `activate(name, {force})`: re-points a managed slot straight at the directory of a managed home, under the slot lock, refusing while a session in the
 * current slot account is live (B7). `~/.claude.json` is replaced first, then `~/.claude`; on Windows, where a
 * rename cannot replace a junction, the link is removed and created again. When `~/.claude` cannot be replaced,
 * `~/.claude.json` is put back, or the error says where it has to lead. Returns the recomputed `slot()`.
 */
export function activate(inputs: Inputs, name: string, opts: SlotOptions = {}): Promise<SlotInfo> {
  return guarded(() =>
    locked(inputs, async (ctx) => {
      const { current, dir } = await activatable(ctx, name);
      const run = async (): Promise<SlotInfo> => {
        await notInUse(ctx, await ctx.configHome(current), opts.force === true, opts.exemptPids ?? []);
        await repoint(ctx, dir);
        return slotState(new Ctx(inputs)); // discovery again: the slot may have changed what it finds
      };
      return { lock: slotLock(ctx), run };
    }, slotLockUnless),
  );
}

/** The checks of `activate`. It gives the account in the slot and the directory the slot is to lead to. */
async function activatable(ctx: Ctx, name: string): Promise<{ current: string; dir: string }> {
  const s = await slotState(ctx);
  if (s.state === "unsupported") throw new MultiAccountError("SLOT_UNSUPPORTED", "slot is unsupported here");
  requireSlotName(name);
  const target = await ctx.gate(name);
  if (s.state !== "managed" || s.name === null) throw new MultiAccountError("SLOT_STATE", "the slot is not managed");
  const dir = await ctx.realDir(target);
  for (const f of [".credentials.json", ".claude.json"]) {
    const p = ctx.P.join(dir, f);
    const st = await lstatOrNull(ctx, p);
    if (st !== null && (f === ".credentials.json" ? isLink(st.type) : st.type !== "file")) {
      throw new MultiAccountError("SLOT_TARGET_INVALID", `${f} of ${target.name} cannot be used in the slot`, p);
    }
  }
  return { current: s.name, dir };
}

/** Creates a link under a temporary name and renames it over `path`. */
async function renameOver(ctx: Ctx, target: string, path: string, kind: "file" | "dir"): Promise<void> {
  const tmp = `${path}.tmp.${ctx.tempId()}`;
  await ctx.fs.symlink(target, tmp, kind);
  try {
    await ctx.fs.rename(tmp, path);
  } catch (e) {
    await removeLink(ctx, tmp).catch(() => undefined);
    throw e;
  }
}

/** Removes `~/.claude` and makes it again, for Windows, where a rename cannot replace a junction. */
async function remake(ctx: Ctx, target: string, path: string): Promise<void> {
  const old = await ctx.fs.readlink(path);
  await removeLink(ctx, path);
  try {
    await ctx.fs.symlink(target, path, "dir");
  } catch (e) {
    try {
      await ctx.fs.symlink(old, path, "dir");
    } catch {
      throw new MultiAccountError("IO_ERROR", `${path} was removed and has to be made a link to ${old} again: ${message(e)}`, path);
    }
    throw e;
  }
}

/** Points both links of a managed slot at a directory, or leaves both as they are. */
async function repoint(ctx: Ctx, dir: string): Promise<void> {
  const L = ctx.P.join(ctx.home, ".claude");
  const J = ctx.P.join(ctx.home, ".claude.json");
  const AJ = ctx.P.join(dir, ".claude.json");
  const was = await ctx.fs.readlink(J);
  await renameOver(ctx, AJ, J, "file");
  try {
    if (ctx.inputs.platform === "win32") await remake(ctx, dir, L);
    else await renameOver(ctx, dir, L, "dir");
  } catch (cause) {
    if (await linksTo(ctx, J, AJ)) {
      const back = await renameOver(ctx, was, J, "file").then(() => true, () => false);
      if (back) throw cause;
    }
    throw new MultiAccountError("IO_ERROR", `${J} could not be put back and has to be made a link to ${was} again: ${message(cause)}`, J);
  }
}
