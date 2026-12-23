// On which account a running Claude Code works (SPEC B3). A port of go/processaccount.go.
import { Ctx, isObject } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { processOverriddenBy, settingsClosed } from "./env.js";
import { guarded } from "./errors.js";
import { SESSION_ID } from "./sessionref.js";
import { recordStatus } from "./sessions.js";
import type { Detected, DetectedAccount, DetectOptions, Inputs } from "./types.js";

export interface ProcessAccount {
  account: DetectedAccount;
  /** What the process last recorded, null when it has no record. Only with a record is it certain that it is a Claude Code. */
  sessionId: string | null;
}

/** Decides between the records and the environment, whose account is the current one of `d` when it is known. */
async function decide(ctx: Ctx, pid: number, d: Detected, envKnown: boolean): Promise<ProcessAccount | null> {
  /** The session id of the record, by the key of the account that has it. */
  const records = new Map<string, string | null>();
  let recorded: DetectedAccount | undefined;
  for (const a of d.accounts) {
    const r = await ctx.readJson(ctx.P.join(a.configDir, "sessions", `${pid}.json`));
    if (!isObject(r) || (await recordStatus(ctx, pid, r)) !== "live") continue;
    recorded = a;
    const id = r["sessionId"];
    records.set(a.key, typeof id === "string" && SESSION_ID.test(id) ? id : null);
  }
  const def = ctx.defaultHome();
  if (!envKnown) {
    // it may have been started as plain claude, which goes where ~/.claude leads now
    if (recorded === undefined || records.size !== 1 || ((await ctx.canMove(def)) && (await ctx.key(def)) !== recorded.key)) return null;
    return { account: recorded, sessionId: records.get(recorded.key) ?? null };
  }
  const account = d.current;
  if (account === null || (await ctx.directoryState(account.configDir)) !== "ok") return null;
  if (!records.has(account.key) && records.size > 0) return null;
  if (records.size !== 1 && (await ctx.canMove(ctx.env["CLAUDE_CONFIG_DIR"] || def))) return null;
  return { account, sessionId: records.get(account.key) ?? null };
}

/**
 * `accountOfProcess(pid, {logins})` (B3): on which account a running Claude Code works, from the record that it keeps and,
 * on Linux, from its environment. Null when that cannot be told: the process is gone, the two do not agree, the settings
 * of the account send its sessions elsewhere or cannot be read, or `~/.claude` is a link that leads to another account
 * than the one with the record.
 *
 * Without the environment, so on macOS and Windows, it is the account in which the process was recorded, unless
 * `~/.claude` is a link that leads elsewhere now. That can be wrong when a link was changed since the process started: B3
 * has the list.
 *
 * `overriddenBy` is what replaces the login for this process, also `CLAUDE_SECURESTORAGE_CONFIG_DIR` when only the
 * process has it. For a process that is no Claude Code it is the account that one started with the same environment would
 * use.
 */
export function accountOfProcess(inputs: Inputs, pid: number, opts: DetectOptions = {}): Promise<ProcessAccount | null> {
  return guarded(async () => {
    const table = inputs.processTable;
    if (!table || !Number.isInteger(pid) || pid < 1) return null;
    const before = await table.lookup(pid);
    if (before === null || before.lookupError) return null;
    let env = (await table.environ?.(pid)) ?? null;
    if (env && !env["HOME"]) env = null;
    if (env) {
      const ctx = new Ctx(inputs);
      const home = env["HOME"] as string;
      if (!ctx.P.isAbsolute(home) || !(await ctx.sameDir(home, inputs.home))) return null; // it has another ~/.claude
    }
    const ctx = new Ctx(env ? { ...inputs, env } : inputs);
    const logins = opts.logins !== false;
    const { detected } = await new Describer(ctx, logins).survey();
    const found = await decide(ctx, pid, detected, env !== null);
    if (found === null) return null;
    const { configDir } = found.account;
    if ((await redirectWarnings(ctx, configDir)).length > 0 || (await settingsClosed(ctx, configDir))) return null;
    const account = env && logins ? { ...found.account, overriddenBy: await processOverriddenBy(ctx, configDir) } : found.account;
    // another process can have got the number meanwhile
    const after = await table.lookup(pid);
    if (after === null || after.lookupError || after.procStart !== before.procStart || after.procStartFt !== before.procStartFt) return null;
    return { account, sessionId: found.sessionId };
  });
}
