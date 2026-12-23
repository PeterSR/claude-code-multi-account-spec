// Whether to ask before an account goes on with a conversation (SPEC B8). A port of go/organizations.go.
import { Ctx } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { loginMayBeReplaced } from "./env.js";
import { guarded, MultiAccountError } from "./errors.js";
import { allHops } from "./hops.js";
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
   * `false`. On the same account it is only true when somebody has signed in to another organization there since, and the
   * session was not moved there with that login.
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
   * How to go on, null when this account does not look where the session is: take that of `moveSession` then. Use it only after the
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

/** Whether the settings of an account send its sessions to `dir`. */
export async function leadsTo(ctx: Ctx, configDir: string, dir: string): Promise<boolean> {
  const [away] = await redirectWarnings(ctx, configDir);
  return away?.target !== undefined && ctx.P.isAbsolute(away.target) && ctx.oneDir(away.target, dir);
}

/**
 * Whether what an account sends may go to another organization than that of its login: something replaces the login, or
 * its settings send the sessions elsewhere, and then the credentials are taken from there.
 */
export async function mayBeElsewhere(ctx: Ctx, configDir: string): Promise<boolean> {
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

/** The organizations that a transcript names, that of the last owner first. */
function organizationsIn(content: Pick<Transcript, "owner" | "orgsSeen">): string[] {
  return [...new Set([content.owner?.organizationUuid, ...content.orgsSeen].filter(isLoginId))];
}

const knownId = (x: unknown): string | null => (isLoginId(x) ? x : null);

/**
 * Whether the user agreed to what an account does with a session by moving it there (B8): the last hop record of the
 * session into this account names an organization and the login that is used now, and the transcript names no
 * organization that the record does not. Whatever is odd means no, since that only asks once more.
 */
async function agreed(
  ctx: Ctx,
  id: string,
  content: Pick<Transcript, "owner" | "orgsSeen">,
  place: { configDir: string; globalConfig: string },
): Promise<boolean> {
  const hops = await allHops(ctx, ctx.inputs);
  if (hops.length === 0) return false;
  const describer = new Describer(ctx, false);
  const a = await describer.accountAt(place.configDir, await describer.detectQuick());
  for (let i = hops.length - 1; i >= 0; i--) {
    const { from, to } = hops[i] as unknown as Record<"from" | "to", Record<string, unknown>>;
    const home = to["home"] ?? null;
    const here = home === a.home && (a.home !== null || a.aliases.includes(to["account"] as string));
    if (to["sessionId"] !== id || !here) continue;
    const organization = knownId(to["organizationUuid"]);
    if (organization === null) return false; // it shows no agreement to any organization
    const used = (await mayBeElsewhere(ctx, place.configDir)) ? null : await identityFor(ctx.inputs, place);
    if (knownId(to["accountUuid"]) !== knownId(used?.accountUuid) || organization !== knownId(used?.organizationUuid)) return false;
    const named = [organization, knownId(from["organizationUuid"])];
    return organizationsIn(content).every((o) => named.includes(o));
  }
  return false;
}

/**
 * Compares the organizations that a conversation in `sessionDir` has been sent to with that of the account in `configDir`
 * (B8), and says whether that is the account that the session is in. All of `Organizations` but `resume`, and without what
 * the user agreed to.
 */
export async function crossing(
  ctx: Ctx,
  content: Pick<Transcript, "owner" | "orgsSeen" | "orgUnknown">,
  sessionDir: string,
  globalConfig: string,
  configDir: string,
): Promise<{ found: Omit<Organizations, "resume">; same: boolean }> {
  const seen = organizationsIn(content);
  const target = (await identityFor(ctx.inputs, { globalConfig }))?.organizationUuid;
  const to = isLoginId(target) ? target : null;
  const same = (await ctx.oneDir(sessionDir, configDir)) || (await leadsTo(ctx, configDir, sessionDir));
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
  return { found: { ask, crosses, reason, from, to: replaced || to === null ? null : await organization(to) }, same };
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
    const { found, same } = await crossing(ctx, content, configDir, place.globalConfig, place.configDir);
    if (!same) return { ...found, resume: null };
    const id = ctx.P.split(transcriptPath).parts.at(-1)?.replace(/\.jsonl$/, "") ?? "";
    const moved = await agreed(ctx, id, content, place).catch(() => false);
    const ask = found.ask && !moved;
    let resume: Resume | null = null;
    // `claude --resume` looks where the settings of the account lead, and not in its own directory then
    if ((await redirectWarnings(ctx, place.configDir)).length === 0 || (await leadsTo(ctx, place.configDir, configDir))) {
      const differ = loginsDiffer(content.owner, await identityFor(inputs, place));
      // where nobody was asked although something is not known, the refusal of Claude Code is the question
      resume = resumeArgs(id, content.cwd, differ !== false && (moved || ask || found.reason === null));
    }
    return { ...found, ask, resume };
  });
}
