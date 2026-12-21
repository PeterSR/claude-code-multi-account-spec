import type { LimitInput } from "./state.js";
import type { Usage } from "./types.js";
import { isObject, parseRfc3339 } from "./ctx.js";

const LAST_SECOND_OF_9999 = 253402300799;
const isNumber = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

/**
 * `limitFromStatusLine(payload, now)` (B5): entries for `markLimited` from a status line payload. Looks at
 * `rate_limits.five_hour` and then `rate_limits.seven_day`; a window gives an entry when its `used_percentage` is a
 * number of at least 100 and its `resets_at` is a number of Unix epoch seconds later than `now`. `until` is the
 * reset instant with the fraction dropped, UTC, whole seconds. Never fails: input it does not understand gives no
 * entries. The caller adds `updatedBy`.
 */
export function limitFromStatusLine(payload: unknown, now: Date): LimitInput[] {
  const limits = isObject(payload) ? payload["rate_limits"] : undefined;
  if (!isObject(limits)) return [];
  const nowS = now.getTime() / 1000;
  const out: LimitInput[] = [];
  for (const window of ["five_hour", "seven_day"] as const) {
    const w = limits[window];
    if (!isObject(w)) continue;
    const [pct, resets] = [w["used_percentage"], w["resets_at"]];
    if (!isNumber(pct) || !(pct >= 100) || !isNumber(resets) || !(resets > nowS)) continue;
    const whole = Math.floor(resets);
    if (whole > LAST_SECOND_OF_9999) continue;
    out.push({ window, model: null, until: new Date(whole * 1000).toISOString().replace(/\.\d{3}Z$/, "Z"), reason: "rate_limit" });
  }
  return out;
}

/**
 * `limitFromStopFailure(input, lastPayload, now)` (B5): for a hook input whose `error` is `rate_limit` the last
 * status line payload decides (the hook carries no reset time), otherwise no entries. `lastPayload` may be null.
 */
export function limitFromStopFailure(input: unknown, lastPayload: unknown, now: Date): LimitInput[] {
  return isObject(input) && input["error"] === "rate_limit" ? limitFromStatusLine(lastPayload, now) : [];
}

/** The keys of the cached usage that limit Claude Code, as window and model. */
const USAGE_WINDOWS = [
  ["five_hour", "five_hour", null],
  ["seven_day", "seven_day", null],
  ["seven_day_opus", "seven_day", "opus"],
  ["seven_day_sonnet", "seven_day", "sonnet"],
] as const;

/**
 * `limitFromUsage(usage, now)` (B5): entries for `markLimited` from the result of `usage`, one for each window at
 * 100 percent or more that resets after `now`. A stale cache, or null, gives none. The caller adds `updatedBy`.
 */
export function limitFromUsage(usage: Usage | null, now: Date): LimitInput[] {
  const out: LimitInput[] = [];
  if (usage === null || usage.stale) return out;
  for (const [key, window, model] of USAGE_WINDOWS) {
    const w = Object.hasOwn(usage.windows, key) ? usage.windows[key] : undefined;
    if (!w || w.utilization === null || !(w.utilization >= 100)) continue;
    const us = parseRfc3339(w.resetsAt);
    if (us === null || !(us > now.getTime() * 1000)) continue;
    const until = new Date(Math.floor(us / 1_000_000) * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
    out.push({ window, model, until, reason: "rate_limit" });
  }
  return out;
}
