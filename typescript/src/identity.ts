import { Ctx, isObject } from "./ctx.js";
import type { Entry } from "./ctx.js";
import { guarded } from "./errors.js";
import { isLink } from "./fs.js";
import { usageFrom, usageOf } from "./usage.js";
import { placeOf } from "./place.js";
import type { AccountArg, Credentials, Identity, Inputs, ResolveResult, Usage } from "./types.js";

/** Global config of a reference (gated) or of an account object, whose missing `globalConfig` gives no data. */
async function globalConfig(ctx: Ctx, target: GlobalConfigOf): Promise<Record<string, unknown> | null> {
  const path = typeof target === "object" ? (target?.globalConfig ?? null) : await ctx.globalConfigPath((await ctx.gate(target)).name);
  return path === null ? null : readConfig(ctx, path);
}

type GlobalConfigOf = AccountArg | Pick<ResolveResult, "globalConfig">;

async function readConfig(ctx: Ctx, path: string): Promise<Record<string, unknown> | null> {
  const d = await ctx.readJson(path);
  return isObject(d) ? d : null;
}

/** A string value, else null (a missing key and a value of any other type are both null). */
const str = (x: unknown): string | null => (typeof x === "string" ? x : null);

/**
 * `identity(account)`: who is logged in, read from `oauthAccount` in the global config (B2).
 * A status line should pass the account of `accountOfHook`, whose `globalConfig` is the file `claude` really uses.
 * No credential is read. Null when there is no data.
 */
export function identity(inputs: Inputs, account: AccountArg): Promise<Identity | null> {
  return identityOf(inputs, account);
}

/** `identityFor(resolution)`: as `identity`, from the resolution's `globalConfig`. */
export function identityFor(inputs: Inputs, res: Pick<ResolveResult, "globalConfig"> | null): Promise<Identity | null> {
  return identityOf(inputs, res);
}

function identityOf(inputs: Inputs, target: GlobalConfigOf): Promise<Identity | null> {
  return guarded(async () => {
    const d = await globalConfig(new Ctx(inputs), target);
    const o = d?.["oauthAccount"];
    if (!isObject(o)) return null;
    return {
      emailAddress: str(o["emailAddress"]),
      accountUuid: str(o["accountUuid"]),
      organizationName: str(o["organizationName"]),
      organizationUuid: str(o["organizationUuid"]),
      organizationType: str(o["organizationType"]),
      billingType: str(o["billingType"]),
      userRateLimitTier: str(o["userRateLimitTier"]),
      organizationRateLimitTier: str(o["organizationRateLimitTier"]),
    };
  });
}

/**
 * `usage(account)`: how much of its limits an account has used, from the best source there is (B2):
 * `inputs.usageSource`, a report published with `publishUsage`, or the usage Claude Code cached.
 */
export function usage(inputs: Inputs, account: AccountArg): Promise<Usage | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    if (typeof account === "object") {
      const p = placeOf(account);
      return p ? usageFrom(ctx, await readConfig(ctx, p.globalConfig), p.name) : null;
    }
    const homes = await ctx.lookup(account);
    if (homes.length > 1) return usageOf(ctx, homes);
    const home = homes[0] as Entry;
    return usageFrom(ctx, await readConfig(ctx, await ctx.globalConfigPath(home.name)), home.name);
  });
}

/** `usageFor(resolution)`: as `usage`, for the login in the resolution's `globalConfig`. */
export function usageFor(
  inputs: Inputs,
  res: (Pick<ResolveResult, "globalConfig"> & { account?: string | null; name?: string | null }) | null,
): Promise<Usage | null> {
  return guarded(async () => {
    if (res === null || res.globalConfig === null) return null;
    const ctx = new Ctx(inputs);
    return usageFrom(ctx, await globalConfig(ctx, res), res.account ?? res.name ?? null);
  });
}

/** Milliseconds since the epoch as RFC 3339 UTC with exactly three fractional digits, or null if out of range. */
function isoMillis(ms: number): string | null {
  const t = new Date(ms);
  return Number.isNaN(t.getTime()) ? null : t.toISOString();
}

/**
 * `credentials(account)`: the stored OAuth token from `<config home>/.credentials.json`, read only, never a
 * keychain (B2). A link there counts as unreadable, as it does for Claude Code (O_NOFOLLOW). The refresh
 * token is never returned. An expired token is reported as `expired: true`. Tools MUST NOT refresh tokens:
 * run `claude` under that account instead. Needs `inputs.clock`.
 */
export function credentials(inputs: Inputs, account: AccountArg): Promise<Credentials | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    let dir: string;
    if (typeof account === "object") {
      const p = placeOf(account);
      if (!p) return null;
      dir = p.configDir;
    } else dir = await ctx.configHome((await ctx.gate(account)).name);
    const path = ctx.P.join(dir, ".credentials.json");
    try {
      if (isLink((await ctx.fs.lstat(path)).type)) return null;
    } catch {
      return null;
    }
    const data = await ctx.readJson(path);
    const o = isObject(data) ? data["claudeAiOauth"] : undefined;
    if (!isObject(o) || typeof o["accessToken"] !== "string" || o["accessToken"] === "") return null;
    const ms = o["expiresAt"];
    const expiresAt = typeof ms === "number" ? isoMillis(ms) : null;
    const now = ctx.requireClock().now().getTime();
    const scopes = Array.isArray(o["scopes"]) ? o["scopes"].filter((s): s is string => typeof s === "string") : [];
    const strOrNull = (x: unknown): string | null => (typeof x === "string" ? x : null);
    return {
      source: "file",
      path,
      accessToken: o["accessToken"],
      expiresAt,
      expired: typeof ms === "number" && expiresAt !== null && ms <= now,
      scopes,
      subscriptionType: strOrNull(o["subscriptionType"]),
      rateLimitTier: strOrNull(o["rateLimitTier"]),
    };
  });
}
