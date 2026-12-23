import { Ctx, isObject } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { isAbsent } from "./fs.js";
import { mustPlace } from "./place.js";
import type { AccountArg, Inputs, LiveSession, SessionStatus } from "./types.js";

/**
 * `liveSessions(account)`: reads `<config home>/sessions/<pid>.json` (B3). Only canonical file names count
 * (`[1-9][0-9]{0,9}.json`). The pid domain and start marker are compared as SPEC B3 says: another domain
 * is `unknown`, a missing process is `dead`, `procStartFt` (else `procStart`) equal is `live` and different
 * is `dead`, and a record with no marker for an existing pid is `unknown`. Sorted by pid.
 */
export function liveSessions(inputs: Inputs, account: AccountArg, opts: { records?: boolean } = {}): Promise<LiveSession[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const found =
      typeof account === "object"
        ? await readSessionsIn(ctx, mustPlace(account).configDir)
        : await readSessions(ctx, (await ctx.gate(account)).name);
    if (opts.records !== true) for (const s of found) delete s.record;
    return found;
  });
}

/** Session listing without the account gate (shared with B4 and B7). */
export async function readSessions(ctx: Ctx, name: string): Promise<LiveSession[]> {
  return readSessionsIn(ctx, await ctx.configHome(name));
}

export async function readSessionsIn(ctx: Ctx, configDir: string): Promise<LiveSession[]> {
  try {
    return (await scanSessions(ctx, configDir)).sessions;
  } catch {
    return []; // what cannot be read is no record, for a read
  }
}

/** The session records of a config home, and those that are there and cannot be read. */
export async function scanSessions(ctx: Ctx, configDir: string): Promise<{ sessions: LiveSession[]; unread: { pid: number; path: string }[] }> {
  const dir = ctx.P.join(configDir, "sessions");
  let names: string[];
  try {
    names = await ctx.fs.readdir(dir);
  } catch (e) {
    if (isAbsent(e)) return { sessions: [], unread: [] };
    throw new MultiAccountError("IO_ERROR", `cannot list ${dir}: ${e instanceof Error ? e.message : String(e)}`, dir);
  }
  const out: LiveSession[] = [];
  const unread: { pid: number; path: string }[] = [];
  for (const n of names) {
    const m = /^([1-9][0-9]{0,9})\.json$/.exec(n);
    if (!m) continue;
    const path = ctx.P.join(dir, n);
    const d = await ctx.readJson(path);
    const pid = Number(m[1]);
    if (!isObject(d)) {
      if (d === undefined && (await unreadable(ctx, path))) unread.push({ pid, path });
      continue;
    }
    const status = await recordStatus(ctx, pid, d);
    const sid = d["sessionId"];
    out.push({ pid, sessionId: typeof sid === "string" ? sid : null, status, record: d });
  }
  return { sessions: out.sort((a, b) => a.pid - b.pid), unread };
}

/** The status of the record that the process `pid` has left (B3). */
export async function recordStatus(ctx: Ctx, pid: number, record: Record<string, unknown>): Promise<SessionStatus> {
  const domain = record["pidDomain"];
  if (domain !== undefined && domain !== null && domain !== ctx.inputs.pidDomain) return "unknown";
  const proc = (await ctx.inputs.processTable?.lookup(pid)) ?? null;
  const ft = record["procStartFt"];
  const ps = record["procStart"];
  if (proc === null) return "dead";
  if (proc.lookupError) return "unknown";
  if (typeof ft === "string" && ft !== "") return proc.procStartFt === ft ? "live" : "dead";
  if (typeof ps === "string") return proc.procStart === ps ? "live" : "dead";
  return "unknown";
}

/** Whether a file is there and cannot be opened or read. */
async function unreadable(ctx: Ctx, path: string): Promise<boolean> {
  try {
    if ((await ctx.fs.stat(path)).type !== "file") return false;
    await ctx.readBytes(path, [], 1);
    return false;
  } catch (e) {
    return !isAbsent(e);
  }
}

/**
 * Refuses to change the files of a config home that a session uses (B3): the one with `id`, or any without it. A
 * record that cannot be read counts as unknown and as that session. `exempt` are pids that do not count.
 */
export async function notInUse(ctx: Ctx, configDir: string, force: boolean, exempt: readonly number[], id?: string): Promise<void> {
  const { sessions, unread } = await scanSessions(ctx, configDir);
  refuseIfBlocked(sessions.filter((s) => !exempt.includes(s.pid)), force, id);
  const record = force ? undefined : unread.find((r) => !exempt.includes(r.pid));
  if (record !== undefined) {
    throw new MultiAccountError(
      "SESSION_LIVE",
      `${record.path} cannot be read, so whether this session runs is unknown; remove the file if it is left over, or pass force`,
    );
  }
}

/**
 * The status of a session for somebody who wants to change its files: at least unknown when a record or the list
 * of them cannot be read.
 */
export async function statusFor(ctx: Ctx, configDir: string, id: string): Promise<"live" | "unknown" | "dead" | "none"> {
  let found: Awaited<ReturnType<typeof scanSessions>> | null = null;
  try {
    found = await scanSessions(ctx, configDir);
  } catch {
    /* cannot be listed */
  }
  const states = new Set((found?.sessions ?? []).filter((s) => s.sessionId === id).map((s) => s.status));
  if (states.has("live")) return "live";
  if (found === null || found.unread.length > 0 || states.has("unknown")) return "unknown";
  return states.has("dead") ? "dead" : "none";
}

/**
 * Throws SESSION_LIVE when a session blocks: it is `live`, or `unknown` and `force` is not set (`force` never
 * overrides `live`). With `sessionId` only that session counts.
 */
export function refuseIfBlocked(sessions: readonly LiveSession[], force: boolean, sessionId?: string): void {
  for (const s of sessions) {
    if (sessionId !== undefined && s.sessionId !== sessionId) continue;
    if (s.status === "live") throw new MultiAccountError("SESSION_LIVE", `a live session blocks this (pid ${s.pid})`);
    if (s.status === "unknown" && !force) {
      throw new MultiAccountError("SESSION_LIVE", `a session of unknown state blocks this (pid ${s.pid}); pass force to override`);
    }
  }
}

/**
 * `sessionOfPid(account, pid)`: the `sessionId` of `<config home>/sessions/<pid>.json`, or null (B3). Claude Code
 * rewrites the record when the conversation changes, so this is the current session of that process. No
 * liveness check.
 */
export function sessionOfPid(inputs: Inputs, account: AccountArg, pid: number): Promise<string | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const configDir =
      typeof account === "object" ? mustPlace(account).configDir : await ctx.configHome((await ctx.gate(account)).name);
    if (!Number.isInteger(pid) || pid < 1) return null;
    const d = await ctx.readJson(ctx.P.join(configDir, "sessions", `${pid}.json`));
    return isObject(d) && typeof d["sessionId"] === "string" && d["sessionId"] !== "" ? d["sessionId"] : null;
  });
}
