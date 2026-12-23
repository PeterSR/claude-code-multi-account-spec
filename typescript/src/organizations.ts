// Whether to ask before an account goes on with a conversation (SPEC B8). A port of go/organizations.go.
import { Ctx } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { loginMayBeReplaced } from "./env.js";
import { guarded, MultiAccountError } from "./errors.js";
import type { Resume } from "./hops.js";
import { identityFor } from "./identity.js";
import { scan } from "./locate.js";
import type { SessionLocation, SessionOwner, Transcript } from "./locate.js";
import { isLoginId, loginOf, sameLogin } from "./login.js";
import { mustPlace } from "./place.js";
import type { AccountArg, Identity, Inputs } from "./types.js";

/** An organization of a login. */
export interface Organization {
  uuid: string;
  /** What the login of an account on this machine calls it, null when no login here knows it. Show `uuid` then. */
  name: string | null;
}

/**
 * Why `crosses` is `"unknown"` or `to` is null: no organization is known for the account, for example because nobody is
 * signed in; something such as an API key replaces the login of the account; something replaces the login of the account
 * that the session is in, so what was said may have gone to somebody that the transcript does not name; or the transcript
 * does not say everywhere which organization it went to.
 */
export type OrganizationsReason = "account_unknown" | "account_login_replaced" | "session_login_replaced" | "session_unknown";

/** Whether to ask before an account goes on with a conversation (B8). */
export interface Organizations {
  /**
   * Whether the user MUST be asked first. On another account than the one the session is in it is `crosses` other than
   * `false`. On the same account it is only true when somebody has signed in to another organization there since.
   */
  ask: boolean;
  /** Whether the conversation would reach an organization that does not have it: its admins can read it then. */
  crosses: boolean | "unknown";
  /** Why `crosses` is `"unknown"` or `to` is null, else null. */
  reason: OrganizationsReason | null;
  /** The organizations that have the conversation, those that differ from that of the account first. */
  from: Organization[];
  /** The organization that the account sends it to, null when nobody knows: nobody is signed in, or something may replace the login. */
  to: Organization | null;
  /**
   * How to go on, null when the session is not in this account: take that of `moveSession` then. Use it only after the
   * question of `ask`, since `--allow-account-switch` in it takes away the check of Claude Code.
   */
  resume: Resume | null;
}

/** Compares the owner of a transcript with who is signed in (B8). */
export function loginsDiffer(owner: SessionOwner | null, ident: Identity | null): boolean | "unknown" {
  const [from, to] = [loginOf(owner), loginOf(ident)];
  return from && to ? !sameLogin(from, to) : "unknown";
}

export function resumeArgs(id: string, cwd: string | null, allowSwitch: boolean): Resume {
  return { cwd, args: ["--resume", id, ...(allowSwitch ? ["--allow-account-switch"] : [])] };
}

/** Whether two paths are one config directory. */
async function oneDir(ctx: Ctx, a: string, b: string): Promise<boolean> {
  return (await ctx.key(a)) === (await ctx.key(b)) || ctx.sameDir(a, b);
}

/** Whether the settings of an account send its sessions to `dir`. */
export async function leadsTo(ctx: Ctx, configDir: string, dir: string): Promise<boolean> {
  const [away] = await redirectWarnings(ctx, configDir);
  return away?.target !== undefined && ctx.P.isAbsolute(away.target) && oneDir(ctx, away.target, dir);
}

/**
 * Whether what an account sends may go to another organization than that of its login: something replaces the login, or
 * its settings send the sessions elsewhere, and then the credentials are taken from there.
 */
async function mayBeElsewhere(ctx: Ctx, configDir: string): Promise<boolean> {
  return (await loginMayBeReplaced(ctx, configDir)) || (await redirectWarnings(ctx, configDir)).length > 0;
}

/** An organization with the name that a login on this machine has for it, that in the given global config first. */
function namer(ctx: Ctx, globalConfig: string): (uuid: string) => Promise<Organization> {
  let configs: string[] | undefined;
  return async (uuid) => {
    if (!configs) {
      const d = await new Describer(ctx, false).detectQuick();
      // `current` and `default` can have another global config than their entry in `accounts`
      const others = [d.current, d.default, ...d.accounts].flatMap((a) => (a ? [a.globalConfig] : []));
      configs = [globalConfig, ...others];
    }
    for (const path of configs) {
      const i = await identityFor(ctx.inputs, { globalConfig: path });
      if (i?.organizationUuid === uuid && i.organizationName?.trim()) return { uuid, name: i.organizationName };
    }
    return { uuid, name: null };
  };
}

/**
 * Compares the organizations that a conversation in `sessionDir` has been sent to with that of the account in `configDir`
 * (B8): all of `Organizations` but `resume`.
 */
export async function crossing(
  ctx: Ctx,
  content: Pick<Transcript, "owner" | "orgsSeen" | "orgUnknown">,
  sessionDir: string,
  globalConfig: string,
  configDir: string,
): Promise<Omit<Organizations, "resume">> {
  const seen = [...new Set([content.owner?.organizationUuid, ...content.orgsSeen].filter(isLoginId))];
  const target = (await identityFor(ctx.inputs, { globalConfig }))?.organizationUuid;
  const to = isLoginId(target) ? target : null;
  const same = (await oneDir(ctx, sessionDir, configDir)) || (await leadsTo(ctx, configDir, sessionDir));
  const replaced = await mayBeElsewhere(ctx, configDir);
  const differs = (o: string): boolean => to !== null && o !== to;
  const other = seen.some(differs);

  let reason: OrganizationsReason | null = null;
  if (to === null) reason = "account_unknown";
  else if (replaced) reason = "account_login_replaced";
  else if (other) reason = null;
  else if (!same && (await mayBeElsewhere(ctx, sessionDir))) reason = "session_login_replaced";
  else if (seen.length === 0 || content.orgUnknown) reason = "session_unknown";
  const crosses: Organizations["crosses"] = other ? true : reason === null ? false : "unknown";
  const ask = same ? to !== null && seen.length > 0 && !seen.includes(to) : crosses !== false;

  const organization = namer(ctx, globalConfig);
  const from: Organization[] = [];
  for (const uuid of [...seen.filter(differs), ...seen.filter((o) => !differs(o))]) from.push(await organization(uuid));
  return { ask, crosses, reason, from, to: replaced || to === null ? null : await organization(to) };
}

/**
 * `organizationsOf(session, account)` (B8): whether to ask the user before `account` goes on with the conversation of a
 * session, from `findSession` or `locateSession`, or reads it, and how it goes on. The account can be a reference or an
 * account object. The transcript is read, whatever the entry says: one that cannot be read is `IO_ERROR`, and a
 * `transcriptPath` or `configDir` that is not absolute is `INVALID_ENTRY`.
 */
export function organizationsOf(inputs: Inputs, session: SessionLocation, account: AccountArg): Promise<Organizations> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    let place: { configDir: string; globalConfig: string };
    if (typeof account === "string") {
      const { name } = await ctx.gate(account);
      place = { configDir: await ctx.configHome(name), globalConfig: await ctx.globalConfigPath(name) };
    } else place = mustPlace(account);
    const { transcriptPath, configDir } = session;
    for (const path of [transcriptPath, configDir]) {
      if (typeof path !== "string" || !ctx.P.isAbsolute(path)) {
        throw new MultiAccountError("INVALID_ENTRY", `the paths of a session must be absolute, got ${JSON.stringify(path)}`);
      }
    }
    const content = await scan(ctx, transcriptPath, session.slug);
    const found = await crossing(ctx, content, configDir, place.globalConfig, place.configDir);
    let resume: Resume | null = null;
    // on an account whose sessions are elsewhere, `claude --resume` does not find it
    if ((await oneDir(ctx, configDir, place.configDir)) && (await redirectWarnings(ctx, place.configDir)).length === 0) {
      const differ = loginsDiffer(content.owner, await identityFor(inputs, place));
      const id = ctx.P.split(transcriptPath).parts.at(-1)?.replace(/\.jsonl$/, "") ?? "";
      // where nobody is asked although something is not known, the refusal of Claude Code is the question
      resume = resumeArgs(id, content.cwd, differ !== false && (found.ask || found.reason === null));
    }
    return { ...found, resume };
  });
}
