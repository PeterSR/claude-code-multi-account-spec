/**
 * Claude Code accounts on a machine, one or several.
 *
 * A program that has to work with one account and with several needs `fromProcess`, `detect`, `launchEnv` and `applyEnv`,
 * and nothing else:
 *
 * - which accounts there are: the `accounts` of `detect`;
 * - start Claude Code on the account that applies in the working directory: `launchEnv`;
 * - start it on an account that the user has chosen: the `launchEnv` of the account that `selectAccounts` gives for its
 *   name. Not `env`, which takes any name, so that a mistyped one starts Claude Code signed out in a new directory;
 * - find the sessions of a project in every account: `sessionsForAll`. All sessions: `allSessions`;
 * - go on with a session of which only the id is known: `findSession`;
 * - tell which account a transcript belongs to, for a program with an index of its own: `accountOfFile`.
 *
 * Show an account by its `label`, and check its `overriddenBy` before saying that its login is used. The other operations
 * are for tools that manage accounts.
 *
 * @example Which accounts there are
 * ```ts
 * for (const account of (await detect(fromProcess())).accounts) console.log(account.label, account.configDir);
 * ```
 * @example Start Claude Code on the account that applies here
 * ```ts
 * const launch = await launchEnv(fromProcess());
 * spawn("claude", [], { env: applyEnv(process.env, launch), stdio: "inherit" });
 * ```
 * @example Start it on an account that the user has chosen by name
 * ```ts
 * const [account] = await selectAccounts(fromProcess(), ["work"]); // ACCOUNT_NOT_FOUND for a name that does not exist
 * if (account?.overriddenBy?.length) console.log("this login is replaced by", account.overriddenBy);
 * if (account) spawn("claude", [], { env: applyEnv(process.env, account.launchEnv), stdio: "inherit" });
 * ```
 * @example The sessions of the project in the working directory, in every account
 * ```ts
 * for (const s of await sessionsForAll(fromProcess(), process.cwd())) console.log(s.configDir, s.id);
 * ```
 * @example Every session of every account
 * ```ts
 * const all = await allSessions(fromProcess());
 * for (const s of all.sessions) console.log(s.mtime, s.transcriptPath);
 * for (const path of all.unread) console.log("cannot be read, so sessions may be missing:", path);
 * ```
 * @example Which account each transcript of an index belongs to
 * ```ts
 * const inputs = fromProcess();
 * const detected = await detect(inputs, { logins: false });
 * for (const path of process.argv.slice(2)) {
 *   const account = await accountOfFile(inputs, path, { detected, logins: false });
 *   if (account) console.log(account.label, path); // to resume it, start Claude Code with account.launchEnv
 * }
 * ```
 *
 * @packageDocumentation
 */
export { canonicalPath, list } from "./accounts.js";
export { accountAt, configDirKey, detect, selectAccounts } from "./detect.js";
export { accountOfFile } from "./file.js";
export { findSession } from "./find.js";
export type { FindSessionOptions, FoundSession, SessionCopy, UnreadPath } from "./find.js";
export { organizationsOf } from "./organizations.js";
export type { Organization, Organizations, OrganizationsReason } from "./organizations.js";
export { accountOfProcess } from "./process-account.js";
export type { ProcessAccount, ProcessReason } from "./process-account.js";
export { accountOfHook } from "./hook.js";
export type { HookAccount, HookReason } from "./hook.js";
export type { AccountOfFileOptions } from "./file.js";
export { applyEnv, launchEnv } from "./launch.js";
export { create } from "./create.js";
export { addAlias, confirmLogin, homes, removeAlias, renameAlias, resolveReference } from "./homes.js";
export type { AliasOptions, AliasResult, ConfirmLoginResult, Home, ResolvedReference } from "./homes.js";
export { credentialLocations, env } from "./env.js";
export { MultiAccountError } from "./errors.js";
export type { ErrorCode, Warning, WarningCode } from "./errors.js";
export { FakeFs } from "./fake-fs.js";
export type { DumpEntry, FakeEntry, FakeFsOptions } from "./fake-fs.js";
export { FsError } from "./fs.js";
export type { FileType, Fs, FsHandle, FsStat, OpenFlag } from "./fs.js";
export { credentials, identity, identityFor, usage, usageFor } from "./identity.js";
export { login, loginFor } from "./login.js";
export { publishUsage } from "./usage.js";
export { osDirs } from "./osdirs.js";
export type { OsDirs } from "./osdirs.js";
export { ancestors, moveSession, planMove, hopsOf } from "./hops.js";
export type { Ancestor, MoveOptions, MovePlan, MoveResult, HopEnd, HopRecord, Resume, StoredHop } from "./hops.js";
export { locateSession } from "./locate.js";
export type { ScannedLocation, SessionLocation, SessionOwner } from "./locate.js";
export { allSessions, projectSlug, sessionsFor, sessionsForAll } from "./project.js";
export type { AccountSession, AllSessions, ProjectSession } from "./project.js";
export { formatSessionRef, parseSessionRef } from "./sessionref.js";
export type { SessionRef } from "./sessionref.js";
export { limitFromStatusLine, limitFromUsage } from "./signals.js";
export { claim, specFile, unclaim, updateSpecFile } from "./spec-file.js";
export { parseMarker } from "./marker.js";
export { NodeFs } from "./node-fs.js";
export type { NodeFsOptions } from "./node-fs.js";
export { fromProcess, NodeProcessTable } from "./process.js";
export { isValidName, reservedNames, validHomeId, validReference } from "./ctx.js";
export { mapConfigDir, resolve } from "./resolve.js";
export { liveSessions, sessionOfPid } from "./sessions.js";
export type * from "./types.js";
export { handoverSession } from "./handover.js";
export type { HandoverOptions, TargetHolds } from "./handover.js";
export { next, nextFrom, poolMembers, pick, pickFrom } from "./pools.js";
export { adopt, activate, slot } from "./slot.js";
export type { SlotInfo, SlotOptions, SlotState } from "./slot.js";
export { available, availableAt, clearLimited, limits, markLimited, markLimitedFor } from "./state.js";
export type { LimitEntry, LimitInput, LimitsResult, LimitView } from "./state.js";
