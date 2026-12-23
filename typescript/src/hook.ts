// The account of the session that runs a hook or a status line (SPEC B3). A port of go/hook.go.
import { Ctx, isObject } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { processOverriddenBy } from "./env.js";
import { guarded } from "./errors.js";
import { accountAbove, homeOfFile } from "./file.js";
import { loginAt } from "./login.js";
import { leadsTo } from "./organizations.js";
import { recordsOf } from "./process-account.js";
import { readSessionsIn } from "./sessions.js";
import type { AccountOfDirectory, Detected, DetectOptions, Inputs } from "./types.js";

/**
 * Why `accountOfHook` cannot tell the account:
 *
 * - `no_account`: there is no transcript path, and the environment leads to no directory that is there.
 * - `unknown_path`: the transcript belongs to no account that can be read here.
 * - `disagree`: the transcript is in another account than `CLAUDE_CONFIG_DIR` names.
 * - `several_accounts`: several accounts share the directory of the transcript, and nothing says which one runs.
 * - `switched`: the session was recorded in other accounts only: `~/.claude`, or another link, leads to this one since.
 * - `redirected`: the settings of the account send its sessions elsewhere.
 */
export type HookReason = "no_account" | "unknown_path" | "disagree" | "several_accounts" | "switched" | "redirected";

export interface HookAccount {
  /** Null when it cannot be told, and `reason` says why. */
  account: AccountOfDirectory | null;
  reason: HookReason | null;
}

/** The account of a payload, or a reason. `known` says whether the environment is that of the session. */
async function sessionAccount(
  ctx: Ctx,
  describer: Describer,
  payload: unknown,
  d: Detected,
): Promise<{ account: AccountOfDirectory; known: boolean } | HookReason> {
  if (!isObject(payload)) return "unknown_path";
  const variable = ctx.env["CLAUDE_CONFIG_DIR"] ?? "";
  const def = ctx.defaultHome();
  const given = payload["transcript_path"];
  let account: AccountOfDirectory;
  let known = true;
  if (given === undefined || given === null || given === "") {
    if (!d.current) return "no_account";
    account = await describer.stated(d.current);
  } else {
    if (typeof given !== "string" || !ctx.P.isAbsolute(given)) return "unknown_path";
    const dir = await homeOfFile(ctx, given, d);
    if (dir === null) return "unknown_path";
    account = await describer.stated(await describer.accountAt(dir, d));
    if (account.state !== "ok") return "unknown_path";
    const isCurrent = d.current !== null && (d.current.key === account.key || (await ctx.sameDir(d.current.configDir, account.configDir)));
    if (variable !== "") {
      if (!d.current || (!isCurrent && d.current.projectsDir !== account.projectsDir)) return "disagree";
      account = await describer.stated(d.current);
      if (account.state !== "ok") return "disagree";
    } else {
      // Claude Code writes the path as its config directory is given, so one inside an account is certain
      const { projectsDir, key } = account;
      const shared = d.accounts.some((b) => b.projectsDir === projectsDir && b.key !== key);
      if (shared && (await accountAbove(ctx, ctx.P.normalize(given), d)) === null) return "several_accounts";
      // one that does not go over the link `~/.claude` was started with the variable, which was taken out since
      const link = await ctx.fs.lstat(def).then((st) => st.type !== "dir" && st.type !== "file", () => false);
      known = isCurrent && (!link || (await ctx.canMove(given)));
      if (known && d.current) account = await describer.stated(d.current);
    }
  }
  if (await recordedElsewhere(ctx, payload, account, d)) return "switched";
  if ((await redirectWarnings(ctx, account.configDir)).length > 0) return "redirected";
  if (!(await ctx.hasOwnConfig(account.configDir))) {
    for (const b of d.accounts) if (await leadsTo(ctx, b.configDir, account.configDir)) return "redirected";
  }
  return { account, known: known && !ctx.env["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"] };
}

/**
 * Whether the session of a payload has its live records in other accounts than `a` only, as after a link was changed.
 * It goes by the pid of Claude Code, else by the session id.
 */
async function recordedElsewhere(ctx: Ctx, payload: Record<string, unknown>, a: AccountOfDirectory, d: Detected): Promise<boolean> {
  const keys: string[] = [];
  const pid = ctx.env["CLAUDE_PID"] ?? "";
  const id = payload["session_id"];
  // also a directory without a name, which `detect` does not list
  const accounts = d.accounts.some((b) => b.key === a.key) ? d.accounts : [...d.accounts, a];
  if (/^[1-9][0-9]{0,9}$/.test(pid)) keys.push(...(await recordsOf(ctx, Number(pid), accounts)).live.map((r) => r.account.key));
  else if (typeof id === "string") {
    for (const b of accounts) {
      const records = await readSessionsIn(ctx, b.configDir);
      if (records.some((s) => s.sessionId === id && s.status === "live")) keys.push(b.key);
    }
  }
  return keys.length > 0 && !keys.includes(a.key);
}

/**
 * `accountOfHook(payload, {logins})` (B3): on which account the session runs that called this program as a hook or a status
 * line. `payload` is the parsed JSON that Claude Code gives on standard input. It always answers: `account` is null when
 * that cannot be told, and `reason` says why: then record nothing about an account.
 *
 * It goes by `transcript_path`, and by the environment only where that has none: Claude Code can take `CLAUDE_CONFIG_DIR`
 * and API keys out of the environment of its children. `overriddenBy` of the account is null when that has happened, which
 * means that nobody knows whether a key replaces the login.
 */
export function accountOfHook(inputs: Inputs, payload: unknown, opts: DetectOptions = {}): Promise<HookAccount> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const describer = new Describer(ctx, false);
    const found = await sessionAccount(ctx, describer, payload, await describer.detectQuick());
    if (typeof found === "string") return { account: null, reason: found };
    const { account, known } = found;
    const logins = opts.logins !== false;
    account.login = logins ? await loginAt(ctx, account.globalConfig) : null;
    account.overriddenBy = logins && known ? await processOverriddenBy(ctx, account.configDir) : null;
    return { account, reason: null };
  });
}
