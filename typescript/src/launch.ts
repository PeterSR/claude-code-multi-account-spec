import { byteCompare, fold } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { stillOverriddenBy } from "./env.js";
import { guarded, MultiAccountError, sortWarnings } from "./errors.js";
import type { Warning } from "./errors.js";
import { checkLogin, refused } from "./homes.js";
import { firstAvailable, members } from "./pools.js";
import { loginWarnings, resolveIn } from "./resolve.js";
import type { DetectedAccount, Env, Inputs, LaunchEnv, LaunchResult, Platform, ResolveOptions } from "./types.js";

/** Picks a member of a pool as `pick` does. When all have run out it is the first one without another login. */
async function fromPool(ctx: Ctx, describer: Describer, pool: string, marker: string, res: LaunchResult): Promise<void> {
  const names = await members(ctx, pool);
  const now = ctx.requireClock().now();
  res.candidates = names;
  let picked = await firstAvailable(ctx, names, now, null);
  if (picked === null) {
    for (const n of names) {
      const e = await ctx.entry(n);
      if (e && !(await refused(ctx, e))) {
        picked = n;
        break;
      }
    }
  }
  if (picked === null) throw new MultiAccountError("ACCOUNT_NOT_FOUND", `no account of the pool "${pool}" can be used`, marker);
  const e = await ctx.entry(picked);
  const d = picked === "default" || !e ? await describer.plainClaude() : await describer.detected(e);
  use(res, d);
  res.overriddenBy = await stillOverriddenBy(ctx, d.configDir);
  // the warnings that resolve gives an account it is told to use
  if (picked !== "default" && ctx.reserved.includes(picked)) {
    res.warnings.push({ code: "RESERVED_NAME", message: `${picked} is a reserved name` });
  }
  if (e) {
    const globalConfig = await ctx.globalConfigPath(picked);
    res.warnings.push(...loginWarnings(ctx, await checkLogin(ctx, e, globalConfig), e, globalConfig));
  }
  res.warnings.push(...(await redirectWarnings(ctx, d.configDir)));
}

function use(res: LaunchResult, d: DetectedAccount): void {
  res.account = d.name;
  res.set = d.launchEnv.set;
  res.unset = d.launchEnv.unset;
}

/**
 * `launchEnv(options)` (B1): how to start Claude Code in the working directory, on the account that applies there. With
 * one account that is no change to speak of. Never start Claude Code after an error: it would run on the wrong account.
 */
export function launchEnv(inputs: Inputs, opts: ResolveOptions = {}): Promise<LaunchResult> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    ctx.needNames = true;
    const r = await resolveIn(ctx, opts);
    const res: LaunchResult = {
      set: {},
      unset: ["CLAUDE_SECURESTORAGE_CONFIG_DIR"],
      account: r.account,
      source: r.source,
      candidates: r.candidates,
      // the change applies what ENV_NOT_APPLIED is about
      warnings: r.warnings.filter((w) => w.code !== "ENV_NOT_APPLIED"),
      overriddenBy: [],
    };
    const describer = new Describer(ctx, false);
    if (r.source === "config-dir") {
      if (r.account === "default") res.account = (await describer.plainClaude()).name;
    } else if (r.pool !== null) {
      await fromPool(ctx, describer, r.pool, r.matchedPath as string, res);
    } else if (r.account === "default") {
      const d = await describer.plainClaude();
      if (r.source === "default" && !(await ctx.slotManaged())) {
        res.account = d.name;
        const named = (await ctx.counted()).some((e) => e.name !== "default");
        const def = (await ctx.entry("default"))!;
        if (named && !(await ctx.counts(def))) {
          res.warnings.push({ code: "DEFAULT_UNUSED", message: "no account applies and ~/.claude is not in use: Claude Code will ask for a sign-in" });
        }
      } else use(res, d);
    } else {
      use(res, await describer.detected((await ctx.entry(r.account as string))!));
    }
    if (r.source === "default") {
      for (const e of (await ctx.accounts()).entries) {
        if (e.state === "ok") continue;
        const path = e.name === "default" ? ctx.defaultHome() : ctx.entryPath(e.name);
        const state = (await ctx.shownState(e)) as "gone" | "unreadable" | "conflict";
        res.warnings.push({ code: "ACCOUNT_UNAVAILABLE", message: "this account cannot be looked into, so whether it claims the working directory is not known", path, state });
      }
    }
    if (ctx.hookDropped) {
      for (const k of ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE"]) {
        if (!Object.hasOwn(res.set, k) && !res.unset.includes(k)) res.unset.push(k);
      }
      res.unset.sort(byteCompare);
    }
    if (r.pool === null) res.overriddenBy = await stillOverriddenBy(ctx, r.configDir);
    sortWarnings(res.warnings as Warning[]);
    return res;
  });
}

/**
 * `applyEnv(env, change)` (B1): a copy of `env`, such as `process.env`, without the variables in `change.unset` and with
 * those in `change.set`, for `spawn` or `execFile`. A name in both is set. `platform` is this process's when left out;
 * on Windows names compare without case and the result has the spelling of `set`. Pure.
 */
export function applyEnv(env: Env, change: LaunchEnv, platform: Platform | NodeJS.Platform = process.platform): Record<string, string> {
  const norm = platform === "win32" ? fold : (name: string): string => name;
  const changed = new Set([...change.unset, ...Object.keys(change.set)].map(norm));
  const kept = Object.entries(env).filter((kv): kv is [string, string] => kv[1] !== undefined && !changed.has(norm(kv[0])));
  return Object.fromEntries([...kept, ...Object.entries(change.set)]);
}
