import { encodeUtf8 } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { MultiAccountError } from "./errors.js";
import { fsCode, isLink } from "./fs.js";
import type { Inputs } from "./types.js";

const STALE_MS = 10_000;
const RETRY_STEP_MS = 100;

/**
 * Takes a `proper-lockfile` style lock (`mkdir <lock>`). A lock more than 10 s older than the clock is
 * stale: it is removed and taken once more. A held lock is retried a bounded number of times (at most
 * `lockWaitMs`, default 2000, in 100 ms steps) when the clock can sleep; without `clock.sleep`, as in the
 * conformance harness, it is LOCK_BUSY at once. A lost race on the takeover is LOCK_BUSY too.
 */
export async function takeLock(ctx: Ctx, lock: string): Promise<void> {
  const clock = ctx.requireClock();
  const wait = ctx.inputs.lockWaitMs ?? 0;
  const attempts = clock.sleep && wait > 0 ? Math.max(1, Math.ceil(wait / RETRY_STEP_MS)) : 1;
  for (let i = 0; i < attempts; i++) {
    if (i > 0) await (clock.sleep as (ms: number) => Promise<void>)(RETRY_STEP_MS);
    try {
      await ctx.fs.mkdir(lock, 0o700);
      return;
    } catch (e) {
      if (fsCode(e) !== "EEXIST") throw e;
    }
    let mtimeMs: number;
    try {
      mtimeMs = (await ctx.fs.lstat(lock)).mtimeMs;
    } catch (e) {
      if (fsCode(e) === "ENOENT") continue;
      throw e;
    }
    if (clock.now().getTime() - mtimeMs > STALE_MS) {
      try {
        await ctx.fs.rmdir(lock);
      } catch (e) {
        if (fsCode(e) !== "ENOENT") throw e;
      }
      try {
        await ctx.fs.mkdir(lock, 0o700);
        return;
      } catch (e) {
        if (fsCode(e) !== "EEXIST") throw e;
      }
    }
  }
  throw new MultiAccountError("LOCK_BUSY", `lock is held: ${lock}`, lock);
}

/** Runs `fn` holding the lock `<file>.lock`, releasing it afterwards (also on error). */
export async function withFileLock<T>(ctx: Ctx, file: string, fn: () => Promise<T>): Promise<T> {
  return withLock(ctx, `${file}.lock`, fn);
}

/** Runs `fn` holding the lock directory `lock`. */
export async function withLock<T>(ctx: Ctx, lock: string, fn: () => Promise<T>): Promise<T> {
  await takeLock(ctx, lock);
  try {
    return await fn();
  } finally {
    // a lock that cannot be removed does not make a failure of what was done
    await ctx.fs.rmdir(lock).catch(() => undefined);
  }
}

/** What an operation is going to do: the lock it needs, null for none, and the changes, made with it held. */
export interface Planned<T> {
  lock: string | null;
  run(): Promise<T>;
}

/** How often an operation starts again because it belongs under another lock by now. */
const MAX_PLANS = 10;

/**
 * Runs an operation that takes a lock (A3, "look again under the lock"). `plan` makes every check and says what to do.
 * It runs before the lock is taken, and again with a new `Ctx` once it is held, since whatever was seen before can be
 * different by then. Only the second plan is carried out, so `plan` must not keep anything outside.
 */
export async function locked<T>(inputs: Inputs, plan: (ctx: Ctx) => Promise<Planned<T>>): Promise<T> {
  let last = "";
  for (let i = 0; i < MAX_PLANS; i++) {
    const ctx = new Ctx(inputs);
    const { lock } = await plan(ctx);
    const again = async (): Promise<{ value: T } | null> => {
      const now = await plan(new Ctx(inputs));
      return now.lock === lock ? { value: await now.run() } : null;
    };
    const done = lock === null ? await again() : await inAccountDir(ctx, ctx.P.parent(lock) ?? lock, () => withLock(ctx, lock, again));
    if (done !== null) return done.value;
    last = lock ?? last;
  }
  throw new MultiAccountError("LOCK_BUSY", `what this lock is for changes all the time: ${last}`, last);
}

/**
 * Writes `text` to `path` per the A3 file safety rules, without locking: one symlink hop is followed
 * and the link kept; a temp file `<target>.tmp.<pid>.<12 hex>` (mode 0600, exclusive) is synced and
 * renamed over the target.
 */
export async function writeFileAtomic(ctx: Ctx, path: string, text: string): Promise<void> {
  let target = path;
  try {
    const st = await ctx.fs.lstat(path);
    if (isLink(st.type)) {
      const t = await ctx.fs.readlink(path);
      target = ctx.P.isAbsolute(t) ? t : ctx.P.join(ctx.P.parent(path) ?? "", t);
    }
  } catch (e) {
    if (fsCode(e) !== "ENOENT") throw e;
  }
  const tmp = `${target}.tmp.${ctx.tempId()}`;
  const h = await ctx.fs.open(tmp, ["CREAT_EXCL_WRONLY"], 0o600);
  try {
    try {
      await h.write(encodeUtf8(text));
      await h.sync();
    } finally {
      await h.close();
    }
    await ctx.fs.rename(tmp, target);
  } catch (e) {
    await ctx.fs.unlink(tmp).catch(() => undefined);
    throw e;
  }
}

/** Locked atomic write: `withFileLock` around `writeFileAtomic`. */
export function atomicWrite(ctx: Ctx, path: string, text: string): Promise<void> {
  return withFileLock(ctx, path, () => writeFileAtomic(ctx, path, text));
}

/** Creates `path` with mode 0700, and missing parents inside home (or the state directory and `dir` themselves). */
export async function mkdirState(ctx: Ctx, path: string, state: string, dir: string): Promise<void> {
  const { P, fs } = ctx;
  try {
    await fs.lstat(path);
    return;
  } catch {
    /* missing */
  }
  const parent = P.parent(path);
  const home = P.join(ctx.home);
  if (parent !== null && (parent === state || parent === dir || parent.startsWith(home.replace(/[\\/]+$/, "") + P.sep))) {
    await mkdirState(ctx, parent, state, dir);
  }
  try {
    await fs.mkdir(path, 0o700);
  } catch (e) {
    if (fsCode(e) !== "EEXIST") throw e;
  }
}

/**
 * Runs `fn`, which writes in an account's directory. `~/.claude` is made first when it is missing and `default` is in
 * use, so there is a `~/.claude.json`, and removed again when nothing was written (A3).
 */
export async function inAccountDir<T>(ctx: Ctx, dir: string, fn: () => Promise<T>): Promise<T> {
  const d = (await ctx.entry("default"))!;
  let made = false;
  if (dir === d.dir && (await ctx.counts(d))) {
    const missing = await ctx.fs.lstat(dir).then(
      () => false,
      (e: unknown) => fsCode(e) === "ENOENT",
    );
    if (missing) {
      try {
        await ctx.fs.mkdir(dir, 0o700);
        made = true;
      } catch (e) {
        if (fsCode(e) !== "EEXIST") throw e;
      }
    }
  }
  try {
    return await fn();
  } finally {
    if (made) await ctx.fs.rmdir(dir).catch(() => undefined); // fails when it is not empty
  }
}

/** Removes a link: a junction needs rmdir, a symlink unlink. Never its target. */
export async function removeLink(ctx: Ctx, p: string): Promise<void> {
  const st = await ctx.fs.lstat(p);
  if (st.type === "junction") return ctx.fs.rmdir(p);
  try {
    await ctx.fs.unlink(p);
  } catch (e) {
    if (ctx.inputs.platform !== "win32") throw e;
    await ctx.fs.rmdir(p);
  }
}

/** Removes a file, a link or a whole directory tree. A link is removed, never followed. */
export async function removeAll(ctx: Ctx, p: string): Promise<void> {
  const { fs, P } = ctx;
  const st = await fs.lstat(p);
  if (st.type === "dir") {
    for (const c of await fs.readdir(p)) await removeAll(ctx, P.join(p, c));
    await fs.rmdir(p);
  } else if (st.type === "junction") {
    await fs.rmdir(p);
  } else {
    await fs.unlink(p);
  }
}
