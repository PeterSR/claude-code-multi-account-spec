import { mkdirState, writeFileAtomic } from "./atomic.js";
import { Ctx, isObject, parseRfc3339 } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { osDirs } from "./osdirs.js";
import type { Inputs, Usage, UsageReport } from "./types.js";

const ACCOUNT_UUID = /^[A-Za-z0-9][A-Za-z0-9-]{0,63}$/;
const isNumber = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

const usageDir = (ctx: Ctx): string => ctx.P.join(osDirs(ctx.inputs).state, "usage");
const reportPath = (ctx: Ctx, uuid: string): string => ctx.P.join(usageDir(ctx), `${uuid}.json`);

function staleAt(ctx: Ctx, ms: number): boolean {
  const age = ctx.requireClock().now().getTime() - ms;
  return age < 0 || age > 3_600_000;
}

/** Milliseconds since the epoch as RFC 3339 UTC with exactly three fractional digits, or null if out of range. */
function isoMillis(ms: number): string | null {
  const t = new Date(ms);
  return Number.isNaN(t.getTime()) ? null : t.toISOString();
}

/** The windows of an object, leaving out what is not an object. */
function windowsOf(x: unknown, resetKey: string): Usage["windows"] {
  const windows: Usage["windows"] = {};
  for (const [k, v] of Object.entries(isObject(x) ? x : {})) {
    if (!isObject(v)) continue;
    const [pct, resets] = [v["utilization"], v[resetKey]];
    windows[k] = { utilization: isNumber(pct) ? pct : null, resetsAt: typeof resets === "string" ? resets : null };
  }
  return windows;
}

/** A provider's report as a `usage` result, or null when it has no source or no valid time. */
function fromReport(ctx: Ctx, r: unknown): Usage | null {
  if (!isObject(r) || typeof r["source"] !== "string" || r["source"] === "") return null;
  const us = parseRfc3339(r["fetchedAt"]);
  if (us === null) return null;
  const ms = Math.floor(us / 1000);
  return { source: r["source"], fetchedAt: isoMillis(ms), data: null, windows: windowsOf(r["windows"], "resetsAt"), stale: staleAt(ctx, ms) };
}

async function published(ctx: Ctx, uuid: string | null): Promise<Usage | null> {
  if (uuid === null || !ACCOUNT_UUID.test(uuid)) return null;
  const d = await ctx.readJson(reportPath(ctx, uuid));
  return isObject(d) && d["version"] === 1 && d["accountUuid"] === uuid ? fromReport(ctx, d) : null;
}

/** `cachedUsageUtilization` of a parsed global config. */
function cached(ctx: Ctx, d: Record<string, unknown>): Usage | null {
  const u = d["cachedUsageUtilization"];
  if (!isObject(u)) return null;
  const ms = u["fetchedAtMs"];
  const oauth = d["oauthAccount"];
  const own = isObject(oauth) ? oauth["accountUuid"] : undefined;
  return {
    source: "claude-code",
    fetchedAt: typeof ms === "number" ? isoMillis(ms) : null,
    data: u,
    windows: windowsOf(u["utilization"], "resets_at"),
    stale: typeof ms !== "number" || staleAt(ctx, ms) || u["accountUuid"] !== own,
  };
}

/** The best usage there is for a global config (B2): the program's source, a published report or the cache. */
export async function usageFrom(ctx: Ctx, config: Record<string, unknown> | null, account: string | null): Promise<Usage | null> {
  const d = config ?? {};
  const oauth = d["oauthAccount"];
  const uuid = isObject(oauth) && typeof oauth["accountUuid"] === "string" ? oauth["accountUuid"] : null;
  const own = fromReport(ctx, await ctx.inputs.usageSource?.({ account, accountUuid: uuid }));
  if (own) return own;
  const [cache, pub] = [cached(ctx, d), await published(ctx, uuid)];
  if (!pub) return cache;
  const cacheWins = cache !== null && !cache.stale && (pub.stale || (cache.fetchedAt as string) > (pub.fetchedAt as string));
  return cacheWins ? cache : pub;
}

/**
 * `publishUsage(accountUuid, report)`: publishes a report for every tool on the machine (B2) by replacing
 * `<state>/usage/<accountUuid>.json`. `usage` prefers it over Claude Code's cache while it is the newer of the two.
 * Returns the path. A report or `accountUuid` that is not valid is `INVALID_ENTRY`.
 */
export function publishUsage(inputs: Inputs, accountUuid: string, report: UsageReport): Promise<string> {
  return guarded(async () => {
    const bad = (what: string): MultiAccountError => new MultiAccountError("INVALID_ENTRY", `invalid usage report: ${what}`);
    if (typeof accountUuid !== "string" || !ACCOUNT_UUID.test(accountUuid)) throw bad("accountUuid");
    if (!isObject(report) || typeof report.source !== "string" || report.source === "") throw bad("source");
    const us = parseRfc3339(report.fetchedAt);
    if (us === null) throw bad("fetchedAt");
    if (!isObject(report.windows)) throw bad("windows");
    const windows: Usage["windows"] = {};
    for (const [k, v] of Object.entries(report.windows)) {
      if (!isObject(v)) throw bad(k);
      const { utilization = null, resetsAt = null } = v;
      if (utilization !== null && !(isNumber(utilization) && utilization >= 0)) throw bad(k);
      if (resetsAt !== null && parseRfc3339(resetsAt) === null) throw bad(k);
      windows[k] = { utilization, resetsAt };
    }
    const ctx = new Ctx(inputs);
    const path = reportPath(ctx, accountUuid);
    await mkdirState(ctx, usageDir(ctx), osDirs(inputs).state, usageDir(ctx));
    const fetchedAt = isoMillis(Math.floor(us / 1000));
    // no lock: the whole file is replaced, and the last writer wins
    await writeFileAtomic(ctx, path, `${JSON.stringify({ version: 1, accountUuid, source: report.source, fetchedAt, windows })}\n`);
    return path;
  });
}
