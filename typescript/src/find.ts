// Where a session is and which account goes on with it (SPEC B4). A port of go/find.go.
import { byteCompare } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { chosen, Describer, redirectWarnings } from "./detect.js";
import { stillOverriddenBy } from "./env.js";
import { guarded, MultiAccountError } from "./errors.js";
import { sessionNotFound } from "./handover.js";
import { compareNames, locateAmong, transcriptCwd } from "./locate.js";
import type { SessionLocation } from "./locate.js";
import { loginAt } from "./login.js";
import { mustPlace } from "./place.js";
import { parseSessionRef, SESSION_ID } from "./sessionref.js";
import type { AccountArg, Detected, DetectedAccount, DetectOptions, Inputs } from "./types.js";

/** A session in one account. */
export interface SessionCopy {
  /** The account as `detect` describes it. Its `launchEnv` starts Claude Code there. */
  account: DetectedAccount;
  /** The newest transcript there. `owner` and `orgsSeen` are null, which means that they were not read. In `others` so is `cwd`. */
  session: SessionLocation;
}

/**
 * A path in `unread` of `findSession`. `code` says why it was not looked into: `ACCOUNT_UNAVAILABLE`, `CONFIG_DIR_MISSING`,
 * `LISTING_FAILED` or `IO_ERROR` for what cannot be read now, and `CONFIG_DIR_REDIRECTED` for the settings of an account
 * that keeps its sessions elsewhere.
 */
export interface UnreadPath {
  path: string;
  code: (typeof UNREAD_CODES)[number];
}

/** In the order in which one goes before another for the same path. */
const UNREAD_CODES = ["ACCOUNT_UNAVAILABLE", "CONFIG_DIR_MISSING", "LISTING_FAILED", "IO_ERROR", "CONFIG_DIR_REDIRECTED"] as const;

/**
 * The result of `findSession`: the copy to go on with, and the rest. `session.cwd` is where `claude --resume` has to run,
 * null when the transcript names no such directory or cannot be read.
 */
export interface FoundSession extends SessionCopy {
  /** The session id, without an account in front. */
  id: string;
  /**
   * Whether the session runs, here or in any account of `others`: `live`, else `unknown`, also when the records of one of
   * them cannot be read, else `dead`, else `none`. Ask the user before you resume one that is `live` or `unknown`.
   */
  status: SessionLocation["status"];
  /** The accounts that have the session too, in the order in which they would have been taken. */
  others: SessionCopy[];
  /** The paths that may hold a copy but were not looked into, sorted by path, each once. */
  unread: UnreadPath[];
}

export interface FindSessionOptions extends DetectOptions {
  /**
   * The `configDir` of the account that the session last ran on, when the program stored it. Null or empty means not
   * known. A relative path is `INVALID_ENTRY`, also with an account in front of the id.
   */
  lastOn?: string | null;
  /**
   * The account that it has to be on, as in front of the id: a reference, or an account from `detect` or `accountAt`, or a
   * resolution. With one in front too it is `INVALID_ENTRY`. Null, such as a `current` that is null, is no account and so
   * `ACCOUNT_NOT_FOUND`. Leave it out, or give an empty reference, for no such wish.
   */
  on?: AccountArg | undefined;
}

/** The paths at which there may be an account that `detect` could not look into. What is gone holds nothing. */
async function unseen(ctx: Ctx, d: Detected): Promise<UnreadPath[]> {
  const out: UnreadPath[] = [];
  for (const { code, path } of d.warnings) {
    if (path === undefined) continue;
    if (code === "LISTING_FAILED" || (code === "CONFIG_DIR_MISSING" && !(ctx.P.isAbsolute(path) && (await ctx.directoryState(path)) === "gone"))) {
      out.push({ path, code });
    }
  }
  return [...out, ...d.unavailable.filter((a) => a.state !== "gone").map((a) => ({ path: a.configDir, code: "ACCOUNT_UNAVAILABLE" as const }))];
}

const notSeen = (id: string, path: string): MultiAccountError =>
  new MultiAccountError("IO_ERROR", `session ${id} was not found, and this cannot be read: ${path}`, path);

/** An error for an account whose settings send its sessions elsewhere. */
async function staysHere(ctx: Ctx, a: DetectedAccount): Promise<void> {
  const [away] = await redirectWarnings(ctx, a.configDir);
  if (away) throw new MultiAccountError("CONFIG_DIR_REDIRECTED", `${a.label}: ${away.message} (${away.path})`, away.path, away.target);
}

/** Whether a directory, as settings name it, is that of an account that is searched. */
async function lookedIn(ctx: Ctx, accounts: readonly DetectedAccount[], dir: string | undefined): Promise<boolean> {
  if (dir === undefined || !ctx.P.isAbsolute(dir)) return false;
  const key = await ctx.key(dir);
  for (const a of accounts) {
    if ((await redirectWarnings(ctx, a.configDir)).length > 0) continue;
    if (key === a.key || (await ctx.sameDir(dir, a.configDir))) return true;
  }
  return false;
}

/**
 * `findSession(id, {lastOn, on, logins})` (B4): where a session is and which account goes on with it. `id` is a session id,
 * or `<account>:<id>`, where the account is binding, as is that of `on`: without the session there it is
 * `SESSION_NOT_FOUND`. For an id alone it is the account of `lastOn`, then the one with the newest copy, and of equally new
 * ones the account of this process and then `default`.
 *
 * An account whose settings send its sessions elsewhere is never the answer, since `claude --resume` does not look there.
 * For a bound account, or that of `lastOn`, it is `CONFIG_DIR_REDIRECTED`, and so it is when the session is not found and
 * nothing else was left out. The sessions are in `target` of the error: call `findSession` again with that as `lastOn`, and
 * then start the account with the settings in the `cwd` that it gives, not the account that it gives.
 *
 * Null when no account that `detect` lists has the session, nor that of `lastOn`. When `lastOn` cannot be read it is
 * `ACCOUNT_UNAVAILABLE`, since the copies that can be read may be older. A `lastOn` that is gone, or that does not have
 * the session any more, is passed over. When the session is not found and something could not be read, it is `IO_ERROR`.
 *
 * Only the transcript of the answer is opened, and read until the first line that names its directory.
 */
export function findSession(inputs: Inputs, id: string, opts: FindSessionOptions = {}): Promise<FoundSession | null> {
  return guarded(async () => {
    let front: string | null = null;
    if (typeof id === "string" && id.includes(":")) ({ account: front, sessionId: id } = parseSessionRef(id));
    else if (typeof id !== "string" || !SESSION_ID.test(id)) {
      throw new MultiAccountError("INVALID_SESSION_ID", `invalid session id: ${JSON.stringify(id)}`);
    }
    const ctx = new Ctx(inputs);
    const on = opts.on === "" ? undefined : opts.on;
    if (on !== undefined && front !== null) throw new MultiAccountError("INVALID_ENTRY", `the account of session ${id} is given twice`);
    if (typeof on === "string") front = on;
    const lastOn = opts.lastOn ?? "";
    if (lastOn !== "" && (typeof lastOn !== "string" || !ctx.P.isAbsolute(lastOn))) {
      throw new MultiAccountError("INVALID_ENTRY", `lastOn must be an absolute path, got ${JSON.stringify(lastOn)}`);
    }
    const describer = new Describer(ctx, false);
    const d = await describer.detectQuick();
    const accounts = [...d.accounts];
    /** The index of the entry of an account, which is made when there is none. */
    const index = async (a: DetectedAccount): Promise<number> => {
      for (const [i, b] of accounts.entries()) if (a.key === b.key || (await ctx.sameDir(a.configDir, b.configDir))) return i;
      return accounts.push(a) - 1;
    };
    const described = async (dir: string): Promise<{ state: string; a: DetectedAccount }> => {
      const { state, ...a } = await describer.stated(await describer.accountAt(dir, d));
      return { state, a };
    };
    const bound: number[] = [];
    let last = -1;
    if (front !== null) {
      for (const e of await chosen(ctx, [front])) bound.push(await index(await describer.detected(e)));
    } else if (on !== undefined) {
      const { configDir } = mustPlace(on as Exclude<AccountArg, string>);
      if (typeof configDir !== "string" || !ctx.P.isAbsolute(configDir)) {
        throw new MultiAccountError("INVALID_ENTRY", `the directory of an account must be absolute, got ${JSON.stringify(configDir)}`);
      }
      const { state, a } = await described(configDir);
      front = a.label;
      if (state === "unreadable") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `${a.label} cannot be read now: ${a.configDir}`, a.configDir);
      if (state === "gone") throw sessionNotFound(id, front);
      bound.push(await index(a));
    } else if (lastOn !== "") {
      const { state, a } = await described(lastOn);
      if (state === "unreadable") {
        throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `the session last ran on ${a.label}, which cannot be read now: ${a.configDir}`, a.configDir);
      }
      // a path over a ~/.claude that is a link says nothing about an account that has a path of its own
      const moved = (await ctx.canMove(lastOn)) && (a.home !== null || !(await ctx.canMove(a.configDir)));
      if (state === "ok" && !moved) {
        await staysHere(ctx, a);
        last = await index(a);
      }
    }

    const hits: (SessionCopy & { at: number; ms: number; recordsUnread: boolean })[] = [];
    const unread: string[][] = [];
    const left = await unseen(ctx, d);
    for (const [at, account] of accounts.entries()) {
      const [away] = await redirectWarnings(ctx, account.configDir);
      if (away) {
        if (!(await lookedIn(ctx, accounts, away.target))) left.push({ path: away.path as string, code: "CONFIG_DIR_REDIRECTED" });
        continue;
      }
      const found = await locateAmong(ctx, id, [account], false, true);
      unread[at] = found.unread.sort(byteCompare);
      left.push(...found.unread.map((path) => ({ path, code: "IO_ERROR" as const })));
      const newest = found.entries[0];
      if (newest) hits.push({ account, session: newest.loc, at, ms: newest.ms, recordsUnread: newest.recordsUnread });
    }
    const taken = (h: { at: number }): boolean => h.at === last || bound.includes(h.at);
    const current = (a: DetectedAccount): boolean => d.current?.key === a.key;
    const isDefault = (a: DetectedAccount): boolean => d.default?.key === a.key;
    const first = (x: boolean, y: boolean): number => Number(y) - Number(x);
    hits.sort(
      (x, y) =>
        first(taken(x), taken(y)) ||
        y.ms - x.ms ||
        first(current(x.account), current(y.account)) ||
        first(isDefault(x.account), isDefault(y.account)) ||
        compareNames(x.account.name, y.account.name) ||
        byteCompare(x.account.configDir, y.account.configDir),
    );
    const [best, second] = hits;
    const has = best !== undefined && taken(best);
    if (bound.length > 0) {
      if (!has) {
        // in the order of `accounts` of `detect`
        bound.sort((a, b) => a - b);
        for (const i of bound) await staysHere(ctx, accounts[i] as DetectedAccount);
        const path = bound.flatMap((i) => unread[i] ?? [])[0];
        throw path === undefined ? sessionNotFound(id, front as string) : notSeen(id, path);
      }
      if (second && taken(second)) throw new MultiAccountError("REFERENCE_AMBIGUOUS", `session ${id} is in several homes of ${front}`);
    } else if (last >= 0 && !has) {
      const path = unread[last]?.[0];
      if (path !== undefined) {
        throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `the session last ran on ${accounts[last]?.label}, where this cannot be read now: ${path}`, path);
      }
    }
    const rank = (u: UnreadPath): number => UNREAD_CODES.indexOf(u.code);
    left.sort((x, y) => byteCompare(x.path, y.path) || rank(x) - rank(y));
    const all = left.filter((u, i) => u.path !== left[i - 1]?.path);
    if (best === undefined) {
      const closed = all.find((u) => u.code !== "CONFIG_DIR_REDIRECTED");
      if (closed) throw notSeen(id, closed.path);
      for (const a of accounts) {
        const [away] = await redirectWarnings(ctx, a.configDir);
        if (away && away.path === all[0]?.path) await staysHere(ctx, a);
      }
      return null;
    }
    const copies: SessionCopy[] = [];
    for (const { account, session } of hits) {
      const logins = opts.logins === false ? {} : { login: await loginAt(ctx, account.globalConfig), overriddenBy: await stillOverriddenBy(ctx, account.configDir) };
      copies.push({ account: { ...account, ...logins }, session });
    }
    const [found, ...others] = copies as [SessionCopy, ...SessionCopy[]];
    const cwd = await transcriptCwd(ctx, found.session.transcriptPath, found.session.slug);
    const statuses = new Set(hits.map((h) => h.session.status));
    if (hits.some((h) => h.recordsUnread)) statuses.add("unknown");
    const status = (["live", "unknown", "dead"] as const).find((s) => statuses.has(s)) ?? "none";
    return { id, account: found.account, session: { ...found.session, cwd }, status, others, unread: all };
  });
}
