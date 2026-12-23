import { byteCompare } from "./bytes.js";

/** Error codes defined by the spec (and the harness additions listed in conformance/FORMAT.md). */
export type ErrorCode =
  | "INVALID_NAME"
  | "RESERVED_NAME"
  | "ACCOUNT_NOT_FOUND"
  | "ACCOUNT_UNAVAILABLE"
  | "CLAUDE_NOT_FOUND"
  | "CWD_UNAVAILABLE"
  | "ACCOUNT_EXISTS"
  | "ENV_CONFLICT"
  | "MARKER_INVALID"
  | "CLAIM_CONFLICT"
  | "SPEC_FILE_INVALID"
  | "INVALID_SESSION_ID"
  | "SAME_ACCOUNT"
  | "SESSION_LIVE"
  | "SESSION_EXISTS"
  | "SESSION_NOT_FOUND"
  | "SOURCE_BLOCKED"
  | "SLOT_UNSUPPORTED"
  | "SLOT_STATE"
  | "SLOT_CONFLICT"
  | "DESTINATION_BLOCKED"
  | "SLOT_TARGET_INVALID"
  | "STATE_FILE_INVALID"
  | "INVALID_ENTRY"
  | "SESSION_DIVERGED"
  | "INVALID_SESSION_REF"
  | "REFERENCE_AMBIGUOUS"
  | "ALIAS_CONFLICT"
  | "HOME_NOT_MANAGED"
  | "LAST_ALIAS"
  | "ALIAS_IN_USE"
  | "LOGIN_MISMATCH"
  | "LOGIN_UNKNOWN"
  | "LOCK_BUSY"
  | "IO_ERROR"
  /** Only given by `findSession`. The sessions of the account are in `target` of the error. */
  | "CONFIG_DIR_REDIRECTED";

/** The one error type of the library: a spec code, a human message and, where relevant, a path. */
export class MultiAccountError extends Error {
  readonly code: ErrorCode;
  readonly path: string | null;

  /** Where the sessions of the account are, for `CONFIG_DIR_REDIRECTED`: the value in its settings, when that is a string. */
  readonly target?: string;

  constructor(code: ErrorCode, message?: string, path: string | null = null, target?: string) {
    super(message ?? code);
    this.name = "MultiAccountError";
    this.code = code;
    this.path = path;
    if (target !== undefined) this.target = target;
  }
}

/** Warning codes. Warnings never abort an operation. */
export type WarningCode =
  | "EMPTY_ENV"
  | "ENV_NOT_APPLIED"
  | "NON_CANONICAL_CONFIG_DIR"
  | "NOT_A_DIRECTORY"
  | "MARKER_IGNORED_IN_REPO"
  | "MARKER_UNKNOWN"
  | "CANDIDATE_UNAVAILABLE"
  | "LOGIN_MISMATCH"
  | "LOGIN_UNKNOWN"
  | "RESERVED_NAME"
  | "ACCOUNT_UNAVAILABLE"
  | "CWD_UNAVAILABLE"
  | "NAME_NOT_USABLE"
  | "CONFIG_DIR_REDIRECTED"
  | "CONFIG_DIR_MISSING"
  | "LISTING_FAILED"
  | "DEFAULT_UNUSED";

/** A non-fatal finding. `path` is set when it concerns one file or directory. */
export interface Warning {
  code: WarningCode;
  message: string;
  path?: string;
  /** Where the sessions of the account are, for `CONFIG_DIR_REDIRECTED`: the value in its settings. */
  target?: string;
  /** That of the account, for `ACCOUNT_UNAVAILABLE`. For `gone` a program need not stop. */
  state?: "gone" | "unreadable" | "conflict";
}

/** The order of every `warnings` list (A4): those without a path first, as found, then by path and code. */
export function sortWarnings(warnings: Warning[]): Warning[] {
  return warnings.sort((a, b) => {
    if (a.path === undefined || b.path === undefined) return (a.path === undefined ? 0 : 1) - (b.path === undefined ? 0 : 1);
    return byteCompare(a.path, b.path) || byteCompare(a.code, b.code);
  });
}

/**
 * Runs `fn` and turns any unexpected filesystem error (anything with a string `code` that is not already a
 * MultiAccountError) into IO_ERROR with the path involved, so callers never see a raw platform error.
 */
export async function guarded<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (e) {
    if (e instanceof MultiAccountError) throw e;
    if (typeof e === "object" && e !== null && typeof (e as { code?: unknown }).code === "string") {
      const p = (e as { path?: unknown }).path;
      throw new MultiAccountError("IO_ERROR", e instanceof Error ? e.message : String(e), typeof p === "string" ? p : null);
    }
    throw e;
  }
}
