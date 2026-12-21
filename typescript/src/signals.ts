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

/** The keys of the cached usage that limit Claude Code, as window and model. */
const USAGE_WINDOWS = [
  ["five_hour", "five_hour", null],
  ["seven_day", "seven_day", null],
  ["seven_day_opus", "seven_day", "opus"],
  ["seven_day_sonnet", "seven_day", "sonnet"],
] as const;

/**
 * `limitFromUsage(usage, now)` (B5): entries for `markLimited` from the result of `usage`, one for each window or
 * meter at 100 percent or more that resets after `now`, and the later reset when both report the same limit.
 * `model` is Claude Code's scope key, such as `opus`, not a model id. A stale cache, or null, gives none. The caller adds `updatedBy`.
 */
export function limitFromUsage(usage: Usage | null, now: Date): LimitInput[] {
  const out: LimitInput[] = [];
  if (usage === null || usage.stale) return out;
  const add = (window: string, model: string | null, percent: number | null, resetsAt: string | null): void => {
    if (percent === null || !(percent >= 100)) return;
    const us = parseRfc3339(resetsAt);
    if (us === null || !(us > now.getTime() * 1000)) return;
    const until = new Date(Math.floor(us / 1_000_000) * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
    const i = out.findIndex((o) => o.window === window && o.model === model);
    const entry = { window, model, until, reason: "rate_limit" };
    if (i < 0) out.push(entry);
    // both are UTC with whole seconds, so they compare as text
    else if (until > (out[i] as LimitInput).until) out[i] = entry;
  };
  for (const [key, window, model] of USAGE_WINDOWS) {
    const w = Object.hasOwn(usage.windows, key) ? usage.windows[key] : undefined;
    if (w) add(window, model, w.utilization, w.resetsAt);
  }
  for (const l of usage.limits ?? []) {
    if (l.kind === "session") add("five_hour", null, l.percent, l.resetsAt);
    else if (l.kind === "weekly_all") add("seven_day", null, l.percent, l.resetsAt);
    else if (l.kind === "weekly_scoped" && l.scopeKey !== null) add("seven_day", l.scopeKey, l.percent, l.resetsAt);
  }
  return out;
}
