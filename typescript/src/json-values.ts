import { MAX_DEPTH, MAX_JSON_BYTES } from "./ctx.js";
import { MultiAccountError } from "./errors.js";

/** Whether `value` holds a number that is not finite, which `JSON.stringify` would write as null. */
export function hasNonFinite(value: unknown): boolean {
  const todo: unknown[] = [value];
  while (todo.length > 0) {
    const v = todo.pop();
    if (typeof v === "number") {
      if (!Number.isFinite(v)) return true;
    } else if (typeof v === "object" && v !== null) for (const c of Object.values(v)) todo.push(c);
  }
  return false;
}

/**
 * Whether JSON holds `value` as it is: nothing is written as something else or left out, but a key with `undefined`.
 * A circular value is deeper than a file may be, and one that uses a list many times is longer than a file may be.
 */
function isJson(value: unknown): boolean {
  const todo: [unknown, number][] = [[value, 1]];
  let size = 0;
  while (todo.length > 0) {
    const [v, depth] = todo.pop() as [unknown, number];
    size += typeof v === "string" ? v.length + 1 : 1;
    if (size > MAX_JSON_BYTES) return false;
    if (v === null || typeof v === "string" || typeof v === "boolean") continue;
    if (typeof v === "number") {
      if (!Number.isFinite(v)) return false;
      continue;
    }
    if (typeof v !== "object" || depth > MAX_DEPTH || "toJSON" in v) return false;
    if (Array.isArray(v)) {
      if (v.length > MAX_JSON_BYTES) return false;
      for (const c of v) todo.push([c, depth + 1]);
      continue;
    }
    // a plain object, also one of another realm: a Date or a Map would not be written as what it is
    const proto = Object.getPrototypeOf(v) as object | null;
    if (proto !== null && Object.getPrototypeOf(proto) !== null) return false;
    for (const [k, c] of Object.entries(v)) {
      size += k.length;
      if (c !== undefined) todo.push([c, depth + 1]);
    }
  }
  return true;
}

/** A value of the caller as it will be in a file, without the keys that have `undefined`. INVALID_ENTRY if not JSON. */
export function asJson<T>(value: T): T {
  try {
    if (isJson(value)) return JSON.parse(JSON.stringify(value)) as T;
  } catch {
    // a getter or a proxy that throws, or a result too long for a string
  }
  throw new MultiAccountError("INVALID_ENTRY", "the value is not one that JSON can hold");
}
