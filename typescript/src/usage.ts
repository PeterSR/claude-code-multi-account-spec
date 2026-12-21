import { mkdirState, writeFileAtomic } from "./atomic.js";
import { Ctx, isObject, parseRfc3339 } from "./ctx.js";
import type { Entry } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { osDirs } from "./osdirs.js";
import { loginKey, loginOf } from "./login.js";
import type { Inputs, Login, Usage, UsageLimit, UsageReport } from "./types.js";

const isNumber = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

const usageDir = (ctx: Ctx): string => ctx.P.join(osDirs(ctx.inputs).state, "usage");
const reportPath = (ctx: Ctx, l: Login): string => ctx.P.join(usageDir(ctx), `${loginKey(l)}.json`);

function staleAt(ctx: Ctx, ms: number): boolean {
  const age = ctx.requireClock().now().getTime() - ms;
  return age < 0 || age > 3_600_000;
}

/** Milliseconds since the epoch as RFC 3339 UTC with exactly three fractional digits, or null if out of range. */
function isoMillis(ms: number): string | null {
  const t = new Date(ms);
  return Number.isNaN(t.getTime()) ? null : t.toISOString();
}

/** The first of the values that is a number. Claude Code rounds percentages up, so its precise ones come first. */
const firstNumber = (...xs: unknown[]): number | null => xs.find(isNumber) ?? null;

/** Claude Code's list of meters, leaving out those of one surface: they do not limit an account. */
function cachedLimits(x: unknown): UsageLimit[] {
  return limitsOf(
    (Array.isArray(x) ? x : [])
      .filter(isObject)
      .filter((l) => !isObject(l["scope"]) || (l["scope"]["surface"] ?? null) === null)
      .map((l) => ({
        kind: l["kind"],
        scopeKey: l["scope_key"],
        percent: firstNumber(l["percent_precise"], l["percent"]),
        resetsAt: l["resets_at"],
      })),
  );
}

/** The meters of a list, leaving out what is not an object with a kind. */
function limitsOf(x: unknown): UsageLimit[] {
  const out: UsageLimit[] = [];
  for (const l of Array.isArray(x) ? x : []) {
    if (!isObject(l) || typeof l["kind"] !== "string" || l["kind"] === "") continue;
    const [scopeKey, resetsAt] = [l["scopeKey"], l["resetsAt"]];
    out.push({
      kind: l["kind"],
      scopeKey: typeof scopeKey === "string" && scopeKey !== "" ? scopeKey : null,
      percent: firstNumber(l["percent"]),
      resetsAt: typeof resetsAt === "string" ? resetsAt : null,
    });
  }
  return out;
}

/** The windows of an object, leaving out what is not an object. */
function windowsOf(x: unknown, resetKey: "resetsAt" | "resets_at"): Usage["windows"] {
  const windows: Usage["windows"] = {};
  for (const [k, v] of Object.entries(isObject(x) ? x : {})) {
    if (!isObject(v)) continue;
    const resets = v[resetKey];
    const precise = resetKey === "resets_at" ? v["utilization_precise"] : null;
    windows[k] = { utilization: firstNumber(precise, v["utilization"]), resetsAt: typeof resets === "string" ? resets : null };
  }
  return windows;
}

/** A provider's report as a `usage` result, or null when it has no source or no valid time. */
function fromReport(ctx: Ctx, r: unknown): Usage | null {
  if (!isObject(r) || typeof r["source"] !== "string" || r["source"] === "") return null;
  const us = parseRfc3339(r["fetchedAt"]);
  if (us === null) return null;
  const ms = Math.floor(us / 1000);
  return { source: r["source"], fetchedAt: isoMillis(ms), data: null, windows: windowsOf(r["windows"], "resetsAt"), limits: limitsOf(r["limits"]), stale: staleAt(ctx, ms) };
}

async function published(ctx: Ctx, l: Login | null): Promise<Usage | null> {
  if (l === null) return null;
  const d = await ctx.readJson(reportPath(ctx, l));
  if (!isObject(d) || d["version"] !== 2) return null;
  return d["accountUuid"] === l.accountUuid && d["organizationUuid"] === l.organizationUuid ? fromReport(ctx, d) : null;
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
    limits: cachedLimits(isObject(u["utilization"]) ? u["utilization"]["limits"] : null),
    stale: typeof ms !== "number" || staleAt(ctx, ms) || u["accountUuid"] !== own,
  };
}

/** The better one of the published report and Claude Code's cache. */
async function recorded(ctx: Ctx, d: Record<string, unknown>, login: Login | null): Promise<Usage | null> {
  const [cache, pub] = [cached(ctx, d), await published(ctx, login)];
  if (!pub) return cache;
  const cacheWins = cache !== null && !cache.stale && (pub.stale || (cache.fetchedAt as string) > (pub.fetchedAt as string));
  return cacheWins ? cache : pub;
}

/** The best usage there is for a global config (B2): the program's source, a published report or the cache. */
export async function usageFrom(ctx: Ctx, config: Record<string, unknown> | null, account: string | null): Promise<Usage | null> {
  const d = config ?? {};
  const login = loginOf(d["oauthAccount"]);
  return fromReport(ctx, await ctx.inputs.usageSource?.({ account, login })) ?? recorded(ctx, d, login);
}

/** The usage of one account that is signed in at several homes: each has its own cache, and the freshest is used. */
export async function usageOf(ctx: Ctx, homes: readonly Entry[]): Promise<Usage | null> {
  const configs = await Promise.all(homes.map(async (e) => ctx.readJson(await ctx.globalConfigPath(e.name))));
  const first = configs[0];
  const login = isObject(first) ? loginOf(first["oauthAccount"]) : null;
  const own = fromReport(ctx, await ctx.inputs.usageSource?.({ account: null, login }));
  if (own) return own;
  let best: Usage | null = null;
  for (const d of configs) {
    const u = await recorded(ctx, isObject(d) ? d : {}, login);
    if (u && (best === null || (best.stale && !u.stale) || (best.stale === u.stale && (u.fetchedAt ?? "") > (best.fetchedAt ?? "")))) best = u;
  }
  return best;
}

/**
 * `publishUsage(login, report)`: publishes a report for every tool on the machine (B2) by replacing
 * the file of that login in `<state>/usage/`. `usage` prefers it over Claude Code's cache while it is the newer of the two.
 * Returns the path. A report or login that is not valid is `INVALID_ENTRY`.
 */
export function publishUsage(inputs: Inputs, login: Login, report: UsageReport): Promise<string> {
  return guarded(async () => {
    const bad = (what: string): MultiAccountError => new MultiAccountError("INVALID_ENTRY", `invalid usage report: ${what}`);
    const l = loginOf(login);
    if (!l) throw bad("login");
    if (!isObject(report) || typeof report.source !== "string" || report.source === "") throw bad("source");
    const us = parseRfc3339(report.fetchedAt);
    if (us === null) throw bad("fetchedAt");
    if (!isObject(report.windows)) throw bad("windows");
    const valid = (percent: unknown, resetsAt: unknown): boolean =>
      (percent === null || (isNumber(percent) && percent >= 0)) && (resetsAt === null || parseRfc3339(resetsAt) !== null);
    const windows: Usage["windows"] = {};
    for (const [k, v] of Object.entries(report.windows)) {
      if (!isObject(v)) throw bad(k);
      const { utilization = null, resetsAt = null } = v;
      if (!valid(utilization, resetsAt)) throw bad(k);
      windows[k] = { utilization, resetsAt };
    }
    const given = report.limits ?? [];
    if (!Array.isArray(given)) throw bad("limits");
    for (const v of given as unknown[]) {
      if (!isObject(v) || typeof v["kind"] !== "string" || v["kind"] === "") throw bad("limits");
      const { scopeKey = null, percent = null, resetsAt = null } = v;
      if ((scopeKey !== null && (typeof scopeKey !== "string" || scopeKey === "")) || !valid(percent, resetsAt)) throw bad(v["kind"]);
    }
    const limits = limitsOf(given);
    const ctx = new Ctx(inputs);
    const path = reportPath(ctx, l);
    await mkdirState(ctx, usageDir(ctx), osDirs(inputs).state, usageDir(ctx));
    const fetchedAt = isoMillis(Math.floor(us / 1000));
    // no lock: the whole file is replaced, and the last writer wins
    await writeFileAtomic(ctx, path, `${JSON.stringify({ version: 2, ...l, source: report.source, fetchedAt, windows, limits })}\n`);
    return path;
  });
}
