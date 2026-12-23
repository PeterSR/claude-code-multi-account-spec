import type { Fs } from "./fs.js";

export type Platform = "linux" | "darwin" | "win32";

/** The environment as a plain map. */
export type Env = Readonly<Record<string, string | undefined>>;

/** Source of the current time. */
export interface Clock {
  now(): Date;
  /** Waits; used only for bounded lock retries. Without it a held lock is LOCK_BUSY at once. */
  sleep?(ms: number): Promise<void>;
}

/**
 * One entry of the process table: the start marker Claude Code records, `procStart` (Linux, macOS) or
 * `procStartFt` (Windows FILETIME string). Opaque strings compared verbatim.
 */
export interface ProcessInfo {
  procStart?: string;
  procStartFt?: string;
  /** True when the lookup itself failed (error, timeout, missing tool): the process may still exist. */
  lookupError?: true;
}

/** The process table seam (B3). Returns null when the pid does not exist. */
export interface ProcessTable {
  lookup(pid: number): Promise<ProcessInfo | null>;
  /**
   * The environment that a process was started with, for `accountOfProcess`. Null when it cannot be read, and also when
   * the process sees other files than the caller, as in a container: its paths mean something else then.
   */
  environ?(pid: number): Promise<Env | null>;
}

/**
 * Everything the library may look at. The core never reads process globals, the real clock,
 * the real filesystem or the real process table; `fromProcess()` fills this from the OS.
 */
export interface Inputs {
  env: Env;
  /** Absolute working directory, or null when it is gone: the working directory of a process can be deleted. */
  cwd: string | null;
  home: string;
  platform: Platform;
  fs: Fs;
  /** Required by operations that write (they stamp times and judge lock staleness). */
  clock?: Clock;
  /** Required by `liveSessions`; without it every session with a matching file is `dead`. */
  processTable?: ProcessTable;
  /** The caller's own pid domain (B3). Sessions from another domain are `unknown`. */
  pidDomain?: string;
  /** OS user name, used for the macOS keychain account when `env.USER` is unset. */
  userName?: string;
  /** False models Windows without permission to create file symlinks (B7). Default true. */
  canCreateSymlinks?: boolean;
  /** Upper bound in ms for waiting on held locks when `clock.sleep` exists, over a whole operation. Default 0 (no wait); `fromProcess` sets 2000. */
  lockWaitMs?: number;
  /** Replaces the embedded reserved-name list. */
  reserved?: readonly string[];
  /** This program's own usage provider (B2), asked first by `usage`. */
  usageSource?: UsageSource;
  /** Returns the `<pid>.<12 hex>` part of temp file names. Default: pid 0 and random hex; `fromProcess` has the real pid. */
  tempId?: () => string;
  /** Returns the id of a new managed home (`h.` and 12 hex digits). Default: random. Tests can set it. */
  homeId?: () => string;
}

/** Options of `resolve` (A4). */
export interface ResolveOptions {
  /** Honour `.claude-code-multi-account` files inside git working trees. Default false. */
  trustRepoMarkers?: boolean;
  /** Ignore `CLAUDE_CODE_MULTI_ACCOUNT` and `CLAUDE_CONFIG_DIR` when the source is `hook`. Default false. */
  ignoreHookEnv?: boolean;
  /** Stop the upward walk after any of these directories. */
  ceilingDirs?: readonly string[];
}

/** The state of an account entry: that of its directory, or `conflict`, a name that means two different directories (macOS, A2). */
export type AccountState = DirectoryState | "conflict";

/**
 * About a directory (A2). `gone` means that nothing is there now, while the directory that would hold it can be listed,
 * or that something else than a directory has its place. `unreadable` means that nobody can tell now: it cannot be looked
 * into, or it may be on a drive that is not mounted. Pass over an account that is gone, for a start or a search, and keep
 * what you have recorded about it. Stop at one that is unreadable.
 */
export type DirectoryState = "ok" | "gone" | "unreadable";

/** One account as reported by `list`. */
export interface Account {
  name: string;
  /** The id of a managed home, null for another. */
  home: string | null;
  configDir: string;
  state: AccountState;
  hasSpecFile: boolean;
  hasGlobalConfig: boolean;
  aliasOf: string | null;
  specError: { code: "SPEC_FILE_INVALID"; path: string } | null;
  warnings: import("./errors.js").Warning[];
}

/** Two or more accounts claiming the same directory. */
export interface ClaimConflict {
  path: string;
  accounts: string[];
}

export interface ListResult {
  accounts: Account[];
  conflicts: ClaimConflict[];
  warnings: import("./errors.js").Warning[];
}

export type MapReason =
  | "not-normalized"
  | "alias-path"
  | "case-mismatch"
  | "default-via-config-dir"
  | "resolved-target"
  | "foreign";

export interface MapConfigDirResult {
  account: string | null;
  canonical: boolean;
  reason: MapReason | null;
  warnings: import("./errors.js").Warning[];
}

export type MarkerKind = "none" | "account" | "default" | "pool" | "list";

export interface MarkerResult {
  kind: MarkerKind;
  /** The account (the first entry of a list). */
  name: string | null;
  pool: string | null;
  /** The ordered accounts the marker allows; empty for `none` and `pool`. */
  candidates: string[];
}

export interface LaunchEnv {
  set: Record<string, string>;
  unset: string[];
}

export type ResolveSource = "env" | "config-dir" | "marker-file" | "claim" | "default";

export interface ResolveResult {
  /** A name, or the id of a managed home that has none, whatever form the reference had. */
  account: string | null;
  /** The id of a managed home, null for another. */
  home: string | null;
  pool: string | null;
  configDir: string | null;
  canonical: boolean;
  reason: MapReason | null;
  source: ResolveSource;
  matchedPath: string | null;
  exists: boolean;
  aliasOf: string | null;
  /** Ordered accounts the binding allows; `account` is the first. Empty for a pool or a foreign directory. */
  candidates: string[];
  /** False only for CLAUDE_CODE_MULTI_ACCOUNT alone naming an account `claude` will not run as (ENV_NOT_APPLIED). */
  applied: boolean;
  /** The effective global config path `claude` will use; null for a pool or a relative CLAUDE_CONFIG_DIR. */
  globalConfig: string | null;
  launchEnv: LaunchEnv | null;
  overriddenBy: string[];
  ignoredMarkers: string[];
  warnings: import("./errors.js").Warning[];
}

/** `managed`, `plain` and `default` have names, `custom` is a directory in a place of the user's own choosing (A1). */
export type AccountKind = "managed" | "plain" | "default" | "custom";

/**
 * An account as `detect`, `selectAccounts` and `accountAt` describe it (A2). Give it to the operations that take an
 * account to read its data, and its `launchEnv` to `applyEnv` to start Claude Code on it.
 */
export interface DetectedAccount {
  /** A reference to it, null when `kind` is `custom`: show `configDir` then. */
  name: string | null;
  /**
   * What to show to a person: the name, or the directory of an account without one. Not a reference: use `name` or
   * `configDir` for that.
   */
  label: string;
  /** The id of a managed home, null for another. */
  home: string | null;
  /** Most programs do not need it. */
  kind: AccountKind;
  /** All its names, sorted bytewise. */
  aliases: string[];
  /** Holds its sessions and settings. Do not export it as `CLAUDE_CONFIG_DIR`: use `launchEnv`. */
  configDir: string;
  /**
   * Where its transcripts are, links followed. Two accounts can share one. A path found by walking it goes to
   * `accountOfFile`. It may not exist.
   */
  projectsDir: string;
  /** The path of its `.claude.json`, which may not exist. */
  globalConfig: string;
  /** Who is signed in, null when nobody is or when logins were left out. */
  login: Login | null;
  /** The change that starts Claude Code on this account. Check `overriddenBy`: an API key in the environment still replaces this login. */
  launchEnv: LaunchEnv;
  /**
   * What still replaces the login when Claude Code is started with `launchEnv`, from the environment of this process and
   * the settings of the account. Empty when nothing does, and null when it was not read, which is only so with
   * `logins: false`.
   */
  overriddenBy: string[] | null;
  /** What to store data about it under. It survives a switch of the slot and a rename of a managed home. */
  key: string;
}

/**
 * What `accountAt` gives. To keep a choice of an account, store the `configDir` of an entry of `accounts` of `detect`,
 * and start with the `launchEnv` that `accountAt` gives for it then. Never store a `launchEnv`.
 */
export type AccountOfDirectory = DetectedAccount & {
  /**
   * About the directory. `gone` is normal for `default` and for a new account. For `custom` it means that Claude Code
   * would start signed out in a new directory.
   */
  state: DirectoryState;
};

/** A `DetectedAccount` that has a name, which every one of `selectAccounts` has. */
export type NamedAccount = DetectedAccount & { name: string };

/**
 * A directory or link that is there but cannot be looked into, for example because its drive is not mounted, or a link
 * that is left of a deleted directory (`gone`). A program that deletes data about accounts it no longer finds has to keep
 * that of the others.
 */
export interface UnavailableAccount {
  /** Null when `kind` is `custom`. */
  name: string | null;
  /** What to show to a person, as in `DetectedAccount`. */
  label: string;
  home: string | null;
  kind: AccountKind;
  configDir: string;
  state: Exclude<DirectoryState, "ok"> | "conflict";
  key: string;
}

/** The result of `detect`. */
export interface Detected {
  /** The accounts to read, each directory once. */
  accounts: DetectedAccount[];
  /**
   * The account this process runs on, null when it is on none. Its directory is in `accounts` too, or in
   * `unavailable`. Its `globalConfig`, `login` and `launchEnv` are those in use now.
   */
  current: DetectedAccount | null;
  /**
   * What plain `claude` uses: what `current` would be without `CLAUDE_CONFIG_DIR`, null when plain `claude` has not
   * been used. When `CLAUDE_CONFIG_DIR` means `~/.claude` it is `current`. It can be signed in to another login than the
   * entry of `accounts` with the same `key`.
   */
  default: DetectedAccount | null;
  unavailable: UnavailableAccount[];
  /**
   * Everything could be listed, `unavailable` is empty and `CLAUDE_CONFIG_DIR` does not name a missing directory. It
   * says nothing about custom directories, except the one this process runs on.
   *
   * Delete a record you have stored when you have just read the directory it came from and the record is not in it.
   * An account that is not in `accounts` is no reason to delete. For data you cannot tie to a directory you read,
   * such as rows under an old path, `complete` must be true as well.
   */
  complete: boolean;
  warnings: import("./errors.js").Warning[];
}

export interface DetectOptions {
  /**
   * False leaves out what takes reading a file of each account: `login` is null and nothing is said about settings
   * that send sessions elsewhere. It is for programs that run on every repaint. Default true.
   */
  logins?: boolean;
}

/** The result of `launchEnv` (B1): the change to the environment, and what it is about. */
export interface LaunchResult extends LaunchEnv {
  /**
   * The account's name, null when `CLAUDE_CONFIG_DIR` names a directory without one. When what applies is `default`
   * and `~/.claude` leads to a named account, this is that name, and the login that runs can be another: take it from
   * `current` of `detect`.
   */
  account: string | null;
  /** What decided. */
  source: ResolveSource;
  /** The accounts there were to choose from, in order, when a marker names several or a pool does. */
  candidates: string[];
  warnings: import("./errors.js").Warning[];
  /** What replaces the login of the account and is still there after the change. */
  overriddenBy: string[];
}

/**
 * Where an account is: a `DetectedAccount`, or the result of `resolve`. The operations on the data of one account take it
 * in place of a reference, with no lookup and no gate.
 */
export interface AccountPlace {
  configDir: string | null;
  globalConfig: string | null;
  home?: string | null;
  /** How Claude Code is started on it, which `credentialLocations` follows. */
  launchEnv?: LaunchEnv | null;
  name?: string | null;
  account?: string | null;
}

/** An account given to an operation: a reference (A2), a place, or null for no account (`detect().current`). */
export type AccountArg = string | AccountPlace | null;

export interface CreateResult {
  name: string;
  /** The id of the new managed home. */
  home: string;
  configDir: string;
}

export interface EnvOptions {
  /**
   * Also unset `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`,
   * `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE`,
   * `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD` and `ANTHROPIC_PROFILE`.
   */
  clearAuthOverrides?: boolean;
}

export interface EnvResult extends LaunchEnv {
  overriddenBy: string[];
}

/** Where Claude Code looks for a login. */
export type CredentialLocation =
  | { file: string }
  | { keychain: { service: string; account: string } }
  | { credentialManager: Record<string, never> };

/**
 * Who is signed in, by Claude Code's own ids (B2). Both are needed: one account can belong to several
 * organizations, each with its own plan and limits.
 */
export interface Login {
  accountUuid: string;
  organizationUuid: string;
}

/** The `oauthAccount` of a global config, under Claude Code's own field names. */
export interface Identity {
  emailAddress: string | null;
  accountUuid: string | null;
  organizationName: string | null;
  organizationUuid: string | null;
  organizationType: string | null;
  billingType: string | null;
  userRateLimitTier: string | null;
  organizationRateLimitTier: string | null;
}

export interface UsageWindow {
  /** Percent used, or null when unknown. */
  utilization: number | null;
  /** When the window resets, or null when unknown. */
  resetsAt: string | null;
}

/** One meter of Claude Code's own list of limits (B2). */
export interface UsageLimit {
  /** Claude Code's name for the meter, such as `session`, `weekly_all` or `weekly_scoped`. */
  kind: string;
  /** Claude Code's short key for what the meter is limited to, such as `fable`, or null for all. */
  scopeKey: string | null;
  percent: number | null;
  resetsAt: string | null;
}

export interface Usage {
  /** Who said so: a provider's name, or `claude-code` for Claude Code's own cache. */
  source: string;
  /** When it was fetched, RFC 3339 UTC with milliseconds, or null when the cache does not say. */
  fetchedAt: string | null;
  /** Claude Code's `cachedUsageUtilization` object verbatim, null from any other source. */
  data: Record<string, unknown> | null;
  /** Each window by Claude Code's own key, such as `five_hour`. */
  windows: Record<string, UsageWindow>;
  /** The meters Claude Code reports by kind, which also name limits of one model. */
  limits: UsageLimit[];
  /** True when it is older than an hour, from the future, undated, or belongs to another account uuid. */
  stale: boolean;
}

/** What a usage provider says about one login (B2). Any program that knows can be a provider. */
export interface UsageReport {
  /** The provider's name, for example `usage-monitor`. */
  source: string;
  /** When the numbers were true, an RFC 3339 instant. */
  fetchedAt: string;
  windows: Record<string, UsageWindow>;
  /** For a provider that knows them. Without it, model limits that have no window of their own are not reported. */
  limits?: UsageLimit[];
}

/** A program's own usage provider (`Inputs.usageSource`). Null when it does not know; a failure reaches the caller of `usage`. */
export type UsageSource = (login: {
  /** The name asked for, or null for a resolution without one. */
  account: string | null;
  /** Who is signed in, or null when nobody is. */
  login: Login | null;
}) => UsageReport | null | Promise<UsageReport | null>;

/** A stored OAuth token, read only. The refresh token is never returned. */
export interface Credentials {
  source: "file";
  path: string;
  accessToken: string;
  /** RFC 3339 UTC with milliseconds, or null when the file has none. */
  expiresAt: string | null;
  /** `expiresAt <= now` with the caller's clock. Never refreshed by this library. */
  expired: boolean;
  scopes: string[];
  subscriptionType: string | null;
  rateLimitTier: string | null;
}

export type SessionStatus = "live" | "dead" | "unknown";

export interface LiveSession {
  pid: number;
  sessionId: string | null;
  status: SessionStatus;
  /**
   * The file as Claude Code wrote it, only with `records`. Its fields are Claude Code's and may change or be missing.
   * Do not pass it on unread: it says what somebody works on and where.
   */
  record?: Record<string, unknown>;
}

export interface HandoverResult {
  /** Relative file paths copied, `/` separated, sorted bytewise. */
  copied: string[];
  /** Relative paths of links, FIFOs and devices that were not copied. */
  skipped: string[];
  /**
   * Absent except when somebody added to the old copy of the transcript in the destination while it was replaced, which
   * only happens with `fastForward`: the full paths of the old transcripts, which stay beside the new ones. Tell the user
   * where they are: lines in them may be missing from the session, and they can be deleted once the user has seen to that.
   */
  kept?: string[];
}
