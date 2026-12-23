import { validReference } from "./ctx.js";
import { MultiAccountError } from "./errors.js";

/** The session id grammar of B4 (and A6): Claude Code ids are UUIDs. */
export const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;

/** A session reference split into its parts (A6). */
export interface SessionRef {
  account: string;
  sessionId: string;
}

const invalid = (given: unknown): MultiAccountError =>
  new MultiAccountError("INVALID_SESSION_REF", `${JSON.stringify(given)} is no session reference, which is <account>:<session-id>`);

function check(account: unknown, sessionId: unknown): void {
  if (typeof account !== "string" || typeof sessionId !== "string" || !validReference(account) || !SESSION_ID.test(sessionId)) {
    throw invalid(`${String(account)}:${String(sessionId)}`);
  }
}

/**
 * `parseSessionRef("<account>:<session-id>")` (A6): splits at the first `:`. A string without one, or whose parts
 * are not an account reference (reservation not applied) or fail the session id grammar, is
 * `INVALID_SESSION_REF`. Nothing is trimmed or case folded. Pure.
 */
export function parseSessionRef(s: string): SessionRef {
  if (typeof s !== "string" || !s.includes(":")) throw invalid(s);
  const i = s.indexOf(":");
  const [account, sessionId] = [s.slice(0, i), s.slice(i + 1)];
  check(account, sessionId);
  return { account, sessionId };
}

/** `formatSessionRef(account, sessionId)`: the reference string, with the same checks as `parseSessionRef`. Pure. */
export function formatSessionRef(account: string, sessionId: string): string {
  check(account, sessionId);
  return `${account}:${sessionId}`;
}
