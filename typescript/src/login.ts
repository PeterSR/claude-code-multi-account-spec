import { Ctx, isObject } from "./ctx.js";
import { guarded } from "./errors.js";
import type { AccountArg, Inputs, Login, ResolveResult } from "./types.js";

const ID = /^[A-Za-z0-9][A-Za-z0-9-]{0,63}$/;

/** Whether a value has the form of an id of a login (SPEC 1). */
export const isLoginId = (x: unknown): x is string => typeof x === "string" && ID.test(x);

/** The login of two ids as read, or null when either is missing or not usable (B2). */
export function loginOf(ids: unknown): Login | null {
  if (!isObject(ids)) return null;
  const { accountUuid, organizationUuid } = ids;
  if (!isLoginId(accountUuid) || !isLoginId(organizationUuid)) return null;
  return { accountUuid, organizationUuid };
}

/** Names the files kept per login. The ids cannot contain a dot. */
export const loginKey = (l: Login): string => `${l.accountUuid}.${l.organizationUuid}`;

export const sameLogin = (a: Login, b: Login): boolean => loginKey(a) === loginKey(b);

export async function loginAt(ctx: Ctx, globalConfig: string): Promise<Login | null> {
  const d = await ctx.readJson(globalConfig);
  return isObject(d) ? loginOf(d["oauthAccount"]) : null;
}

/**
 * `login(account)`: who is signed in to an account, by Claude Code's own ids (B2). Null when nobody is or it uses an
 * API key. Compare logins, not names: a name is only a local alias.
 */
export function login(inputs: Inputs, account: AccountArg): Promise<Login | null> {
  if (typeof account === "object") return loginFor(inputs, account);
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const a = await ctx.gate(account);
    return loginAt(ctx, await ctx.globalConfigPath(a.name));
  });
}

/** `loginFor(resolution)`: as `login`, from the resolution's `globalConfig`. */
export function loginFor(inputs: Inputs, res: Pick<ResolveResult, "globalConfig"> | null): Promise<Login | null> {
  return guarded(async () => (res === null || res.globalConfig === null ? null : loginAt(new Ctx(inputs), res.globalConfig)));
}
