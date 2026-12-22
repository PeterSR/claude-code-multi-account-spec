import { byteCompare } from "./bytes.js";
import { Ctx, isValidName, validReference } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { isOtherLogin } from "./homes.js";
import { isAvailable, otherLoginsFirst } from "./state.js";
import type { Entry } from "./ctx.js";
import type { Inputs } from "./types.js";

export async function members(ctx: Ctx, pool: string): Promise<string[]> {
  if (!isValidName(pool)) throw new MultiAccountError("INVALID_NAME", `invalid pool name: ${JSON.stringify(pool)}`);
  // a list of members cannot say that one is missing
  await ctx.requireListed(ctx.nameDirs());
  const d = await ctx.accounts();
  for (const e of d.entries) {
    if (e.state !== "ok") continue;
    const s = await ctx.specFor(e);
    if (s.status === "invalid") throw new MultiAccountError("SPEC_FILE_INVALID", `invalid spec file: ${s.path}`, s.path);
  }
  const out: { prio: number; name: string }[] = [];
  for (const e of await ctx.primaries()) {
    const s = await ctx.specFor(e);
    if (s.status === "ok" && s.data["pool"] === pool) {
      const p = s.data["priority"];
      out.push({ prio: typeof p === "number" ? p : 0, name: e.name });
    }
  }
  return out.sort((a, b) => b.prio - a.prio || byteCompare(a.name, b.name)).map((m) => m.name);
}

/** The first member that is available and not signed in to another login than the one it is meant for. */
export async function firstAvailable(ctx: Ctx, names: readonly string[], now: Date, model: string | null): Promise<string | null> {
  for (const n of names) {
    if (!(await isOtherLogin(ctx, (await ctx.entry(n)) as Entry)) && (await isAvailable(ctx, n, now, model))) return n;
  }
  return null;
}

/** The first candidate that is a usable home and available. Candidates are given back as they were given. */
async function firstUsableAvailable(ctx: Ctx, cands: readonly string[], now: Date, model: string | null): Promise<string | null> {
  for (const n of cands) {
    const e = await ctx.tryGate(n);
    if (e && !(await isOtherLogin(ctx, e)) && (await isAvailable(ctx, e.name, now, model))) return n;
  }
  return null;
}

/** Candidates after `current` in list order (first occurrence), then those up to and including it; all if absent. */
function afterCurrent(list: readonly string[], current: string): readonly string[] {
  const i = list.indexOf(current);
  return i < 0 ? list : [...list.slice(i + 1), ...list.slice(0, i + 1)];
}

/** `poolMembers(pool)`: the members of a pool in pick order, without availability (B6). */
export function poolMembers(inputs: Inputs, pool: string): Promise<string[]> {
  return guarded(async () => members(new Ctx(inputs), pool));
}

/** `pick(pool, now, {model})`: the available member with the highest priority, ties by name; null if none (B6). */
export function pick(inputs: Inputs, pool: string, now: Date, opts: { model?: string | null } = {}): Promise<string | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    return firstAvailable(ctx, await members(ctx, pool), now, opts.model ?? null);
  });
}

/** `next(pool, current, now, {model})`: the next available member after `current`, wrapping, members with its login last; null if none (B6). */
export function next(
  inputs: Inputs,
  pool: string,
  current: string,
  now: Date,
  opts: { model?: string | null } = {},
): Promise<string | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const list = await members(ctx, pool);
    // a reference to a member's home, such as its id, counts as the member's name
    const home = await ctx.tryGate(current);
    if (home?.rep && !list.includes(current)) current = home.rep.name;
    const order = await otherLoginsFirst(ctx, afterCurrent(list, current), current);
    return firstAvailable(ctx, order, now, opts.model ?? null);
  });
}

/** Validates every candidate: INVALID_NAME for what is not a reference. Unusable ones are skipped later, with no error. */
function checkNames(candidates: readonly string[]): void {
  for (const c of candidates) {
    if (!validReference(c)) throw new MultiAccountError("INVALID_NAME", `invalid account reference: ${JSON.stringify(c)}`);
  }
}

/**
 * `pickFrom(candidates, now, {model})`: the first available account of an ordered list, normally the
 * `candidates` of a resolution (B6). Candidates are references and are validated; those that are not usable accounts are
 * skipped, and so is a home where another account is signed in than the one it is meant for.
 */
export function pickFrom(
  inputs: Inputs,
  candidates: readonly string[],
  now: Date,
  opts: { model?: string | null } = {},
): Promise<string | null> {
  return guarded(async () => {
    checkNames(candidates);
    return firstUsableAvailable(new Ctx(inputs), candidates, now, opts.model ?? null);
  });
}

/**
 * `nextFrom(candidates, current, now, {model})`: the next available candidate after `current`, wrapping (B6).
 * An alias group is one account, so the candidates that are the same account as `current` are passed over until
 * the last step. Candidates with the login of `current` come after all others.
 */
export function nextFrom(
  inputs: Inputs,
  candidates: readonly string[],
  current: string,
  now: Date,
  opts: { model?: string | null } = {},
): Promise<string | null> {
  return guarded(async () => {
    checkNames(candidates);
    const ctx = new Ctx(inputs);
    // every one of them is compared with current, so none may be left unknown
    for (const c of [current, ...candidates]) await ctx.tryGate(c);
    const same = async (c: string): Promise<boolean> => c === current || ctx.sameAccount(await ctx.known(c), await ctx.known(current));
    let pos = -1;
    for (const [i, c] of candidates.entries()) {
      if (await same(c)) {
        pos = i;
        break;
      }
    }
    let order: string[];
    if (pos < 0) order = [...candidates];
    else {
      order = [];
      for (const c of [...candidates.slice(pos + 1), ...candidates.slice(0, pos)]) {
        if (!(await same(c))) order.push(c);
      }
      order.push(candidates[pos] as string);
    }
    return firstUsableAvailable(ctx, await otherLoginsFirst(ctx, order, current), now, opts.model ?? null);
  });
}
