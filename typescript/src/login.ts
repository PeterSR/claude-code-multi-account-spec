import { Ctx, isObject } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import type { Inputs, Login, ResolveResult } from "./types.js";

const ID = /^[A-Za-z0-9][A-Za-z0-9-]{0,63}$/;

/** The login of two ids as read, or null when either is missing or not usable (B2). */
export function loginOf(ids: unknown): Login | null {
  if (!isObject(ids)) return null;
  const { accountUuid, organizationUuid } = ids;
  if (typeof accountUuid !== "string" || !ID.test(accountUuid)) return null;
  if (typeof organizationUuid !== "string" || !ID.test(organizationUuid)) return null;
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
 * `login(name)`: who is signed in to an account, by Claude Code's own ids (B2). Null when nobody is or it uses an
 * API key. Compare logins, not names: a name is only a local alias.
 */
export function login(inputs: Inputs, name: string): Promise<Login | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    await ctx.gate(name);
    return loginAt(ctx, await ctx.globalConfigPath(name));
  });
}

/** `loginFor(resolution)`: as `login`, from the resolution's `globalConfig`. */
export function loginFor(inputs: Inputs, res: Pick<ResolveResult, "globalConfig">): Promise<Login | null> {
  return guarded(async () => (res.globalConfig === null ? null : loginAt(new Ctx(inputs), res.globalConfig)));
}

/**
 * `accountsWithLogin(login)`: turns a login back into names, `default` first, then by name (B2). Several
 * directories can hold one login. A login without two usable ids is `INVALID_ENTRY`.
 */
export function accountsWithLogin(inputs: Inputs, wanted: Login): Promise<string[]> {
  return guarded(async () => {
    const l = loginOf(wanted);
    if (!l) throw new MultiAccountError("INVALID_ENTRY", "invalid login");
    const ctx = new Ctx(inputs);
    const names: string[] = [];
    for (const e of await ctx.primaries()) {
      const own = await loginAt(ctx, await ctx.globalConfigPath(e.name));
      if (own && sameLogin(own, l)) names.push(e.name);
    }
    return names;
  });
}
