// Whether a conversation would reach another organization (SPEC B8). A port of go/organizations.go.
import { Ctx } from "./ctx.js";
import { Describer, redirectWarnings } from "./detect.js";
import { loginMayBeReplaced } from "./env.js";
import { guarded, MultiAccountError } from "./errors.js";
import { identity, identityFor } from "./identity.js";
import { scan } from "./locate.js";
import type { SessionLocation, Transcript } from "./locate.js";
import { isLoginId } from "./login.js";
import { mustPlace } from "./place.js";
import type { AccountArg, Inputs } from "./types.js";

/** One side of `Organizations`. */
export interface Organization {
  uuid: string;
  /** What the login of an account on this machine calls it, null when no login here knows it. Show `uuid` then. */
  name: string | null;
}

/** Whether a conversation would reach another organization (B8). */
export interface Organizations {
  /**
   * Unless it is `false`, ask the user before the account goes on with the conversation, or reads it: the admins of that
   * organization can read it then.
   */
  crosses: boolean | "unknown";
  /**
   * An organization that has the conversation, null when the transcript names none. When `crosses` is `true` it is one that
   * differs from the one of the account.
   */
  from: Organization | null;
  /** The organization that the account sends it to, null when nobody knows: nobody is signed in, or something may replace the login. */
  to: Organization | null;
}

/**
 * Compares the organizations that a conversation has been sent to with that of the account in `configDir` (B8). `from`
 * and `to` are null when they are not known.
 */
export async function crossing(
  ctx: Ctx,
  content: Pick<Transcript, "owner" | "orgsSeen" | "orgUnknown">,
  target: string | null,
  configDir: string,
): Promise<{ crosses: boolean | "unknown"; from: string | null; to: string | null }> {
  const known = [content.owner?.organizationUuid, ...content.orgsSeen].filter(isLoginId);
  let to = isLoginId(target) ? target : null;
  let from = known[0] ?? null;
  let crosses: boolean | "unknown" = "unknown";
  if (to !== null && from !== null) {
    const other = known.find((o) => o !== to);
    if (other !== undefined) [crosses, from] = [true, other];
    else if (!content.orgUnknown) crosses = false;
  }
  // the content goes to the organization of whatever replaces the login, which nobody knows;
  // settings that send the sessions elsewhere take the credentials from there
  if ((await loginMayBeReplaced(ctx, configDir)) || (await redirectWarnings(ctx, configDir)).length > 0) {
    to = null;
    if (crosses === false) crosses = "unknown";
  }
  return { crosses, from, to };
}

/**
 * `organizationsOf(session, account)` (B8): whether the conversation of a session, from `findSession` or `locateSession`,
 * would reach another organization when `account` goes on with it. The account can be a reference or an account object. It
 * is what `crossesOrg` of `planMove` says, and has the names to ask with. The transcript is read, whatever the entry says:
 * one that cannot be read is `IO_ERROR`, and a `transcriptPath` that is not absolute is `INVALID_ENTRY`.
 */
export function organizationsOf(inputs: Inputs, session: SessionLocation, account: AccountArg): Promise<Organizations> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    let place: { configDir: string; globalConfig: string };
    if (typeof account === "string") {
      const { name } = await ctx.gate(account);
      place = { configDir: await ctx.configHome(name), globalConfig: await ctx.globalConfigPath(name) };
    } else place = mustPlace(account);
    const path = session.transcriptPath;
    if (typeof path !== "string" || !ctx.P.isAbsolute(path)) {
      throw new MultiAccountError("INVALID_ENTRY", `the transcript must be an absolute path, got ${JSON.stringify(path)}`);
    }
    const content = await scan(ctx, path, session.slug);
    const target = (await identity(inputs, account))?.organizationUuid ?? null;
    const { crosses, from, to } = await crossing(ctx, content, target, place.configDir);
    let configs: string[] | undefined;
    /** With the name that a login on this machine has for it, that of the account first. */
    const named = async (uuid: string | null): Promise<Organization | null> => {
      if (uuid === null) return null;
      if (!configs) {
        const d = await new Describer(ctx, false).detectQuick();
        // `current` and `default` can have another global config than their entry in `accounts`
        const others = [d.current, d.default, ...d.accounts].flatMap((a) => (a ? [a.globalConfig] : []));
        configs = [place.globalConfig, ...others];
      }
      for (const globalConfig of configs) {
        const i = await identityFor(inputs, { globalConfig });
        if (i?.organizationUuid === uuid && i.organizationName?.trim()) return { uuid, name: i.organizationName };
      }
      return { uuid, name: null };
    };
    return { crosses, from: await named(from), to: await named(to) };
  });
}
