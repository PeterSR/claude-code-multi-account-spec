// On which account a running Claude Code works (SPEC B3). A port of go/processaccount.go.
import { Ctx, isObject } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { processOverriddenBy, settingsClosed } from "./env.js";
import { guarded } from "./errors.js";
import { SESSION_ID } from "./sessionref.js";
import { recordStatus } from "./sessions.js";
import type { Detected, DetectedAccount, DetectOptions, Inputs, ProcessInfo } from "./types.js";

/**
 * Why `accountOfProcess` cannot tell the account, in the order in which they are looked at:
 *
 * - `no_process`: there is no such process.
 * - `unreadable`: something that is needed cannot be read: the process, its directory, or the settings in it.
 * - `other_environment`: it has another home directory, or its records are of another machine or container.
 * - `no_account`: its environment leads to no directory that is there.
 * - `redirected`: the settings of the account send its sessions elsewhere.
 * - `several_records`: it has a record in several accounts, and nothing decides.
 * - `switched`: it was recorded in another account than the one that it leads to now, as after a switch of `~/.claude`.
 * - `not_certain`: its environment cannot be read, and it was recorded in another account than the one that `~/.claude`
 *   leads to. It may have been started there, or `~/.claude` was switched since.
 * - `no_record`: it has no record. Try again for a second or two, and then stop: some processes never write one.
 */
export type ProcessReason =
  | "no_process"
  | "unreadable"
  | "other_environment"
  | "no_account"
  | "redirected"
  | "several_records"
  | "switched"
  | "not_certain"
  | "no_record";

export interface ProcessAccount {
  /** Null when it cannot be told, and `reason` says why. */
  account: DetectedAccount | null;
  /** That of `record`, null when it has none that is valid. */
  sessionId: string | null;
  /**
   * What the process last recorded, as Claude Code wrote it, null when it has no record that is live, or several and
   * nothing decides. Only with a record is it certain that the process is a Claude Code. Its fields are Claude Code's and
   * may change or be missing.
   */
  record: Record<string, unknown> | null;
  /** The account with `record` when `account` is null. */
  recordedIn: DetectedAccount | null;
  reason: ProcessReason | null;
}

/** A live record of a process. */
interface Recorded {
  account: DetectedAccount;
  record: Record<string, unknown>;
}

/** The live records of a process in `accounts`, and whether there are some of another pid domain. */
export async function recordsOf(ctx: Ctx, pid: number, accounts: readonly DetectedAccount[]): Promise<{ live: Recorded[]; foreign: boolean }> {
  const live: Recorded[] = [];
  let foreign = false;
  for (const account of accounts) {
    const record = await ctx.readJson(ctx.P.join(account.configDir, "sessions", `${pid}.json`));
    if (!isObject(record)) continue;
    const domain = record["pidDomain"];
    if ((await recordStatus(ctx, pid, record)) === "live") live.push({ account, record });
    else if (domain !== undefined && domain !== null && domain !== ctx.inputs.pidDomain) foreign = true;
  }
  return { live, foreign };
}

const nothing = (reason: ProcessReason): ProcessAccount => ({ account: null, sessionId: null, record: null, recordedIn: null, reason });

/** Decides between the records and the environment, whose account is the current one of `d` when it is known. */
async function decide(ctx: Ctx, pid: number, d: Detected, envKnown: boolean): Promise<ProcessAccount> {
  const { live, foreign } = await recordsOf(ctx, pid, d.accounts);
  const def = ctx.defaultHome();
  // an account that `~/.claude` leads to can be another one tomorrow, so it takes the only record to know that it was not switched
  const moves = await ctx.canMove(ctx.env["CLAUDE_CONFIG_DIR"] || def);
  const current = envKnown ? d.current : null;
  const state = current && (await ctx.directoryState(current.configDir));
  // the record in the account of the environment
  const own = current ? live.find((r) => r.account.key === current.key) : undefined;
  const only = live.length === 1 ? live[0] : undefined;
  const found = nothing("no_record");
  const take = (r: Recorded): void => {
    const id = r.record["sessionId"];
    found.record = r.record;
    found.sessionId = typeof id === "string" && SESSION_ID.test(id) ? id : null;
  };
  if (only) {
    take(only);
    found.recordedIn = only.account;
  }
  // the directories whose settings matter
  const looked = [current, only?.account].flatMap((a) => (a ? [a.configDir] : []));
  let redirected = false;
  let closed = false;
  for (const dir of looked) {
    redirected ||= (await redirectWarnings(ctx, dir)).length > 0;
    closed ||= await settingsClosed(ctx, dir);
  }
  const no = (reason: ProcessReason): ProcessAccount => ({ ...found, reason });
  if (state === "unreadable" || closed) return no("unreadable");
  if (!envKnown && live.length === 0 && foreign) return no("other_environment");
  if (envKnown && state !== "ok") return no("no_account");
  if (redirected) return no("redirected");
  if (live.length > 1 && (!own || moves)) return no("several_records");
  if (envKnown && only && !own) return no("switched");
  if (!envKnown && only && (await ctx.canMove(def)) && (await ctx.key(def)) !== only.account.key) return no("not_certain");
  if (live.length === 0 && (!envKnown || moves)) return no("no_record");
  if (own) take(own);
  return { ...found, account: current ?? only?.account ?? null, recordedIn: null, reason: null };
}

/**
 * `accountOfProcess(pid, {logins})` (B3): on which account a running Claude Code works, from the record that it keeps and,
 * on Linux, from its environment. It always answers: `account` is null when that cannot be told, and `reason` says why.
 *
 * Without the environment, so on macOS and Windows, it is the account in which the process was recorded, unless
 * `~/.claude` is a link that leads elsewhere now. That can be wrong when a link was changed since the process started: B3
 * has the list.
 *
 * `overriddenBy` is what replaces the login for this process, also `CLAUDE_SECURESTORAGE_CONFIG_DIR` when only the
 * process has it. For a process that is no Claude Code it is the account that one started with the same environment would
 * use.
 *
 * Test it with a child process: a record needs the start time of a process that runs.
 */
export function accountOfProcess(inputs: Inputs, pid: number, opts: DetectOptions = {}): Promise<ProcessAccount> {
  return guarded(async () => {
    if (!Number.isInteger(pid) || pid < 1) return nothing("no_process");
    const table = inputs.processTable;
    if (!table) return nothing("unreadable");
    const notFound = (p: ProcessInfo | null): ProcessReason => (p === null ? "no_process" : "unreadable");
    const before = await table.lookup(pid);
    if (before === null || before.lookupError) return nothing(notFound(before));
    let env = (await table.environ?.(pid)) ?? null;
    if (env && env["HOME"] === undefined) env = null;
    if (env) {
      const ctx = new Ctx(inputs);
      const home = env["HOME"] as string;
      // it has another `~/.claude`, and what Claude Code takes for an empty one is not known
      if (!ctx.P.isAbsolute(home) || !(await ctx.sameDir(home, inputs.home))) return nothing("other_environment");
    }
    const ctx = new Ctx(env ? { ...inputs, env } : inputs);
    const logins = opts.logins !== false;
    const { detected } = await new Describer(ctx, logins).survey();
    const found = await decide(ctx, pid, detected, env !== null);
    if (found.account && env && logins) found.account = { ...found.account, overriddenBy: await processOverriddenBy(ctx, found.account.configDir) };
    // another process can have got the number meanwhile
    const after = await table.lookup(pid);
    if (after === null || after.lookupError) return nothing(notFound(after));
    if (after.procStart !== before.procStart || after.procStartFt !== before.procStartFt) return nothing("no_process");
    return found;
  });
}
