import { encodeUtf8 } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { MultiAccountError } from "./errors.js";
import { fsCode, isLink } from "./fs.js";
import type { Inputs } from "./types.js";

const STALE_MS = 10_000;
const RETRY_STEP_MS = 100;

/** What an operation has waited for locks so far, in ms. `lockWaitMs` bounds it over all its locks and rounds. */
export interface Waited {
  ms: number;
}

/** Makes the directory of a lock. False when it is there already. */
async function makeLock(ctx: Ctx, lock: string): Promise<boolean> {
  try {
    await ctx.fs.mkdir(lock, 0o700);
    return true;
  } catch (e) {
    if (fsCode(e) === "EEXIST") return false;
    throw e;
  }
}

const isStale = (ctx: Ctx, lock: string): Promise<boolean> =>
  ctx.fs.lstat(lock).then(
    (st) => ctx.requireClock().now().getTime() - st.mtimeMs > STALE_MS,
    () => false,
  );

const removeLock = (ctx: Ctx, lock: string): Promise<void> => ctx.fs.rmdir(lock).catch(() => undefined);

/**
 * Takes a lock once: `mkdir <lock>`. A lock more than 10 s older than the clock is stale and is taken over. False when
 * somebody else holds it, a lost takeover included.
 */
async function tryLock(ctx: Ctx, lock: string): Promise<boolean> {
  if (await makeLock(ctx, lock)) return true;
  if (!(await isStale(ctx, lock))) return false;
  // Under a lock of its own, else the fresh lock of somebody who took it over since the look is removed.
  const takeover = `${lock}.takeover`;
  if (!(await makeLock(ctx, takeover))) {
    if (await isStale(ctx, takeover)) await removeLock(ctx, takeover);
    return false;
  }
  try {
    if (!(await isStale(ctx, lock))) return false;
    try {
      await ctx.fs.rmdir(lock);
    } catch (e) {
      if (fsCode(e) !== "ENOENT") throw e;
    }
    return await makeLock(ctx, lock);
  } finally {
    await removeLock(ctx, takeover);
  }
}

/**
 * Takes a `proper-lockfile` style lock. A held lock is retried in 100 ms steps through the clock's `sleep`, for at most
 * `lockWaitMs` over the whole operation, and then it is LOCK_BUSY. Without `clock.sleep`, as in the conformance harness,
 * it is LOCK_BUSY at once.
 */
export async function takeLock(ctx: Ctx, lock: string, waited: Waited = { ms: 0 }): Promise<void> {
  const clock = ctx.requireClock();
  const wait = ctx.inputs.lockWaitMs ?? 0;
  while (!(await tryLock(ctx, lock))) {
    if (!clock.sleep || waited.ms >= wait) throw new MultiAccountError("LOCK_BUSY", `lock is held: ${lock}`, lock);
    const step = Math.min(RETRY_STEP_MS, wait - waited.ms);
    await clock.sleep(step);
    waited.ms += step;
  }
}

/** Runs `fn` holding the lock `<file>.lock`, releasing it afterwards (also on error). */
export async function withFileLock<T>(ctx: Ctx, file: string, fn: () => Promise<T>): Promise<T> {
  return withLock(ctx, `${file}.lock`, fn);
}

/** Runs `fn` holding a lock, releasing it afterwards (also on error). */
export async function withLock<T>(ctx: Ctx, lock: string, fn: () => Promise<T>, waited?: Waited): Promise<T> {
  await takeLock(ctx, lock, waited);
  try {
    return await fn();
  } finally {
    // a lock that cannot be removed does not make a failure of what was done
    await removeLock(ctx, lock);
  }
}

export const slotLock = (ctx: Ctx): string => ctx.P.join(ctx.home, ".claude-slot.lock");

/** With one of these the lock of the slot cannot be made at all here, as where only `~/.claude` can be written. */
const NO_SLOT_LOCK: readonly string[] = ["EACCES", "EPERM", "EROFS"];

/**
 * Runs `fn` with the lock of the slot when `lock` is in `~/.claude`. That directory can become another one while its path
 * stays the same, and the lock of the slot prevents it. It is always taken first. Where it cannot be made for a reason in
 * `NO_SLOT_LOCK`, as in a container that mounts only `~/.claude`, `fn` runs without it. But not for a path through a
 * `~/.claude` that is a link: somebody else can be able to switch it, such as a process outside a sandbox.
 */
async function withSlotLockFor<T>(ctx: Ctx, lock: string, waited: Waited, fn: () => Promise<T>): Promise<T> {
  const slot = slotLock(ctx);
  const claude = ctx.P.join(ctx.home, ".claude");
  const dir = ctx.P.parent(lock) ?? lock;
  const byPath = ctx.samePath(dir, claude); // first, since a switch between the two looks of `sameDir` makes one path two
  // the lock of `adopt` and `activate` is that one, which is in `~/.claude` where that leads to the home directory
  if (lock === slot || (!byPath && !(await ctx.sameDir(dir, claude)))) return fn();
  try {
    await takeLock(ctx, slot, waited);
  } catch (e) {
    if (!NO_SLOT_LOCK.includes(fsCode(e) ?? "")) throw e;
    const plain = await ctx.fs.lstat(claude).then(
      (st) => !isLink(st.type),
      (no: unknown) => fsCode(no) === "ENOENT",
    );
    if (byPath && !plain) throw e;
    return fn();
  }
  try {
    return await fn();
  } finally {
    await removeLock(ctx, slot);
  }
}

/** What an operation is going to do: the lock it needs, null for none, and the changes, made with it held. */
export interface Planned<T> {
  lock: string | null;
  run(): Promise<T>;
}

/** How often an operation starts at most, when it turns out each time that it belongs under another lock by now. */
const MAX_PLANS = 10;

const isBusy = (e: unknown): boolean => e instanceof MultiAccountError && e.code === "LOCK_BUSY";

/**
 * Runs an operation that takes a lock (A3, "look again under the lock"). `plan` makes every check and says what to do.
 * It runs before the lock is taken, and again with a new `Ctx` once it is held, since whatever was seen before can be
 * different by then. Only the second plan is carried out, so `plan` must not keep anything outside.
 *
 * A first plan that fails is not believed when `onFailure` names a lock for its error, since it can have seen the middle
 * of somebody else's change. Its error then counts only when the lock cannot be made, as in a directory that is not
 * writable.
 */
export async function locked<T>(
  inputs: Inputs,
  plan: (ctx: Ctx) => Promise<Planned<T>>,
  onFailure: (ctx: Ctx, error: unknown) => string | null = () => null,
): Promise<T> {
  let last = "";
  const waited: Waited = { ms: 0 };
  for (let i = 0; i < MAX_PLANS; i++) {
    const ctx = new Ctx(inputs);
    let lock: string | null;
    let first: { error: unknown } | null = null;
    try {
      lock = (await plan(ctx)).lock;
    } catch (error) {
      lock = onFailure(ctx, error);
      if (lock === null) throw error;
      first = { error };
    }
    let looked = false;
    const again = async (): Promise<{ value: T } | null> => {
      looked = true;
      const now = await plan(new Ctx(inputs));
      return now.lock === lock ? { value: await now.run() } : null;
    };
    let done: { value: T } | null;
    try {
      const held = lock;
      done =
        held === null
          ? await again()
          : await withSlotLockFor(ctx, held, waited, () =>
              inAccountDir(ctx, ctx.P.parent(held) ?? held, () => withLock(ctx, held, again, waited)),
            );
    } catch (e) {
      if (first !== null && !looked && !isBusy(e)) throw first.error;
      throw e;
    }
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
