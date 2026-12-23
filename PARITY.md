# Library parity matrix

Every library covers the full behaviour of [SPEC.md](SPEC.md) and [docs/REFERENCE.md](docs/REFERENCE.md). Section ids such as A2 and B3
are those of the reference. Method names are idiomatic per
language; **behaviour** must be identical and is enforced by the conformance suite
([`conformance/`](conformance), format in [`conformance/FORMAT.md`](conformance/FORMAT.md)). Any new
op or behaviour lands in the spec, the case files, and **all three libraries** in the same change.

Go package `multiaccount` (`go`), TypeScript package `claude-code-multi-account-core`
(`typescript`), Python distribution `claude-code-multi-account-core` with import name
`claude_code_multi_account` (`python`). Part A is mandatory in every library. Part B ops
apply to the blocks a library ships, but all three ship the same blocks.

Names below record the current library APIs; the libraries must match this table.

## Inputs and seams

| Capability | Go | TypeScript | Python |
|---|---|---|---|
| inputs `{env, cwd, home, platform}`. `cwd` can be gone | `Inputs{Env,Cwd,Home,Platform}`, `Cwd` empty | `Inputs` object, `cwd` null | `Inputs(env, cwd, home, platform)`, `cwd` None |
| options `{trustRepoMarkers, ignoreHookEnv, ceilingDirs}` | `ResolveOptions` | `ResolveOptions` | `ResolveOptions` |
| filesystem seam (FORMAT.md 3.3) | `FS` interface | `Fs` interface | `Fs` protocol |
| process table seam (B3) | `ProcessTable` interface | `ProcessTable` interface | `ProcessTable` protocol |
| environment of a process, optional (B3) | `ProcessEnvironment` interface | optional `environ` of `ProcessTable` | optional `environ` of `ProcessTable` |
| clock seam | `Clock` interface | `Clock` interface | `Clock` protocol |
| real-process convenience wrapper (never used by the core). Must fill `callerPidDomain` and the process table with Claude Code's `pidDomain` and `procStart`/`procStartFt` formulas (B3), `canCreateSymlinks` by probing, and `userName` from the OS user database | `FromProcess()` | `fromProcess()` | `from_process()` |
| id of a new managed home (tests set it; else random) | `Inputs.HomeID` | `Inputs.homeId` | `Inputs.home_id` |
| the forms of a reference (pure) | `ValidReference(s)` | `validReference(s)` | `valid_reference(s)` |
| the form of a home id (pure) | `ValidHomeID(s)` | `validHomeId(s)` | `valid_home_id(s)` |
| the form of a name (pure) | `ValidName(s)` | `isValidName(s)` | not exported |
| reserved names (reads `spec/reserved.json`, embedded at build) | `ReservedNames()` | `reservedNames()` | `reserved_names()` |
| conformance runner | `cmd/conformance-runner` | `src/conformance-runner.ts` (built to `dist/`) | `conformance_runner.py` |

## Operations

| Capability | Case `op` | Spec | Go | TypeScript | Python |
|---|---|---|---|---|---|
| canonical path | `canonical_path` | A2 | `CanonicalPath(in, name)` | `canonicalPath(home, name, platform)` | `canonical_path(home, name, platform)` |
| the accounts on this machine and the current one (`logins: false` leaves out the logins) | `detect` | A2 | `Detect(in, DetectOptions{NoLogins})` returns `*Detected` | `detect(in, {logins})` | `detect(inp, logins=True)` |
| the account of a directory (`logins: false` leaves out the login) | `account_at` | A2 | `AccountAt(in, dir, DetectOptions{NoLogins})` returns `*DetectedAccount` | `accountAt(in, dir, {logins})` | `account_at(inp, dir, logins=True)` |
| the account that a transcript belongs to, or null (`detected` is an earlier result of `detect`; case arg `detected: true` makes one first) | `account_of_file` | A2 | `AccountOfFile(in, path, AccountOfFileOptions{Detected, NoLogins})` returns `*DetectedAccount`, nil for none | `accountOfFile(in, path, {logins, detected})` returns `Promise` of the account or null | `account_of_file(inp, path, logins=True, detected=None)` |
| the account that a running Claude Code works on, or why it cannot be told | `account_of_process` | B3 | `AccountOfProcess(in, pid, DetectOptions{NoLogins})` returns `*ProcessAccount` | `accountOfProcess(in, pid, {logins})` | `account_of_process(inp, pid, logins=True)` |
| the account of the session that called this program as a hook or a status line, or why it cannot be told | `account_of_hook` | B3 | `AccountOfHook(in, payload, DetectOptions{NoLogins})` returns `*HookAccount` | `accountOfHook(in, payload, {logins})` | `account_of_hook(inp, payload, logins=True)` |
| how to start Claude Code here | `launch_env` | B1 | `LaunchEnv(in, opts)` returns `*LaunchResult` | `launchEnv(in, opts)` | `launch_env(inp, opts)` |
| the environment with a change made (pure; case result `{env}`) | `apply_env` | B1 | `ApplyEnv(platform, env, EnvDelta)` takes the `[]string` of `os.Environ()` and returns the one for `exec.Cmd.Env` | `applyEnv(env, change, platform?)` | `apply_env(env, change, platform=None)` |
| what to store data about a config directory under (case result `{key}`) | `config_dir_key` | A2 | `ConfigDirKey(in, dir)` | `configDirKey(in, dir)` | `config_dir_key(inp, dir)` |
| list accounts | `discover` | A2 | `List(in)` | `list(in)` | `list_accounts(in)` |
| what a reference means (`homes`, `login`) | `resolve_reference` | A2 | `ResolveReference(in, ref)` | `resolveReference(in, ref)` | `resolve_reference(inp, ref)` |
| every home once (case result `{homes}`; the libraries return the list) | `homes` | A2 | `Homes(in)` returns `[]Home` | `homes(in)` returns `Home[]` | `homes(inp)` returns `list[Home]` |
| add an alias (`link` matters on macOS) | `add_alias` | A2 | `AddAlias(in, ref, alias, AliasOptions{Link})` | `addAlias(in, ref, alias, {link})` | `add_alias(inp, ref, alias, link=False)` |
| rename an alias | `rename_alias` | A2 | `RenameAlias(in, alias, to)` | `renameAlias(in, alias, to)` | `rename_alias(inp, alias, to)` |
| remove an alias | `remove_alias` | A2 | `RemoveAlias(in, alias, AliasOptions{Link})` | `removeAlias(in, alias, {link})` | `remove_alias(inp, alias, link=False)` |
| record the current login as the one a home is meant for | `confirm_login` | A3 | `ConfirmLogin(in, ref)` | `confirmLogin(in, ref)` | `confirm_login(inp, ref)` |
| resolve | `resolve` | A4 | `Resolve(in, opts)` | `resolve(in, opts)` | `resolve(in, opts)` |
| map a config dir value | `map_config_dir` | A4 step 1 | `MapConfigDir(in, v)` | `mapConfigDir(in, v)` | `map_config_dir(in, v)` |
| parse a marker file | `parse_marker` | A4 marker parsing | `ParseMarker(fs, path)` | `parseMarker(fs, path)` | `parse_marker(fs, path)` |
| create an account | `create` | A2 | `Create(in, name)` | `create(in, name)` | `create(in, name)` |
| launch env delta | `env` | B1 | `Env(in, name, opts)` | `env(in, name, opts)` | `env(in, name, opts)` |
| credential locations | `credential_locations` | B1 | `CredentialLocations(in, name)`, `CredentialLocationsFor(in, account)` | `credentialLocations(in, account)` | `credential_locations(in, account)` |
| stored credentials (read only, no refresh token) | `credentials` | B2 | `Credentials(in, name)` | `credentials(in, name)` | `credentials(in, name)` |
| login of an account (`{accountUuid, organizationUuid}` or null) | `login` | B2 | `LoginOf(in, name)` returns `*Login` | `login(in, name)` | `login(in, name)` |
| login of a resolution | `login` | B2 | `LoginFor(in, res)` | `loginFor(in, res)` | `login_for(in, res)` |
| identity by name (Claude Code's own field names; a value that is not a string is `null`) | `identity` | B2 | `Identity(in, name)` | `identity(in, name)` | `identity(in, name)` |
| identity of a resolution (`{resolve: true}`) | `identity` | B2 | `IdentityFor(in, res)` | `identityFor(in, res)` | `identity_for(in, res)` |
| usage by name, from the best source (`source`, `windows`, `limits`, `stale`) | `usage` | B2 | `Usage(in, name)` | `usage(in, name)` | `usage(in, name)` |
| usage of a resolution | `usage` | B2 | `UsageFor(in, res)` | `usageFor(in, res)` | `usage_for(in, res)` |
| a program's own usage provider (case arg `source`) | `usage` | B2 | `Inputs.UsageSource` `func(UsageLogin) (*UsageReport, error)` | `Inputs.usageSource` `({account, login}) => UsageReport or null`, may be async | `Inputs.usage_source` `(UsageLogin) -> UsageReport or None` |
| publish usage for every tool on the machine (case result `{path}`; the libraries return the path) | `publish_usage` | B2 | `PublishUsage(in, login, report)` | `publishUsage(in, login, report)` | `publish_usage(inp, login, report)` |
| live sessions (`records` adds the whole `record`) | `live_sessions` | B3 | `LiveSessions(in, name, LiveSessionsOptions{Records}...)` | `liveSessions(in, account, {records})` | `live_sessions(in, account, records=False)` |
| session handover (`overwrite`, `force`, `fastForward`; result `copied`, `skipped` and, when not empty, `kept`; errors `SESSION_DIVERGED`, `SOURCE_BLOCKED`) | `handover_session` | B4 | `HandoverSession(in, id, from, to, opts)` with `HandoverOptions{Overwrite, Force, FastForward}` | `handoverSession(in, id, from, to, opts)` with `{overwrite, force, fastForward}` | `handover_session(in, id, from, to, overwrite=False, force=False, fast_forward=False)` |
| mark limited | `mark_limited` | B5 | `MarkLimited(in, name, entry)` | `markLimited(in, name, entry)` | `mark_limited(in, name, entry)` |
| mark limited, for a resolution | `mark_limited` | B5 | `MarkLimitedFor(in, res, entry)` | `markLimitedFor(in, res, entry)` | `mark_limited_for(in, res, entry)` |
| clear limited | `clear_limited` | B5 | `ClearLimited(in, name, window, model)` | `clearLimited(in, name, window, model)` | `clear_limited(in, name, window, model)` |
| available | `available` | B5 | `Available(in, name, now, model)` | `available(in, name, now, {model})` | `available(in, name, model=None)` |
| pick from pool | `pick` | B6 | `Pick(in, pool, now, model)` | `pick(in, pool, now, {model})` | `pick(in, pool, model=None)` |
| next in pool | `next` | B6 | `Next(in, pool, current, now, model)` | `next(in, pool, current, now, {model})` | `next_in_pool(in, pool, current, model=None)` |
| first available of an ordered list | `pick_from` | B6 | `PickFrom(in, candidates, now, model)` | `pickFrom(in, candidates, now, {model})` | `pick_from(in, candidates, model=None)` |
| next available of an ordered list, wrapping | `next_from` | B6 | `NextFrom(in, candidates, current, now, model)` | `nextFrom(in, candidates, current, now, {model})` | `next_from(in, candidates, current, model=None)` |
| limits of an account | `limits` | B5 | `Limits(in, name)` | `limits(in, name)` | `limits(in, name)` |
| when an account is next available | `available_at` | B5 | `AvailableAt(in, name, now, model)` | `availableAt(in, name, now, {model})` | `available_at(in, name, model=None)` |
| pool members in pick order | `pool_members` | B6 | `PoolMembers(in, pool)` | `poolMembers(in, pool)` | `pool_members(in, pool)` |
| session id of a pid | `session_of_pid` | B3 | `SessionOfPid(in, name, pid)`, `SessionOfPidFor(in, account, pid)` | `sessionOfPid(in, account, pid)` | `session_of_pid(in, account, pid)` |
| OS config and state dirs (pure; result `{config, state, data}`) | `os_dirs` | B1 | `OSDirs(in)` returns `OSDirsResult{Config, State, Data}` | `osDirs({env, home, platform})` returns `OsDirs` | `os_dirs(inp)` returns `OsDirs(config, state, data)` |
| project folder name of a cwd (pure) | `project_slug` | B4 | `ProjectSlug(cwd)` | `projectSlug(cwd)` | `project_slug(cwd)` |
| sessions of a project, newest first | `sessions_for` | B4 | `SessionsFor(in, name, cwd)` | `sessionsFor(in, name, cwd)` | `sessions_for(in, name, cwd)` |
| parse a session reference `<account>:<id>` (pure; result `{account, sessionId}`; error `INVALID_SESSION_REF`) | `parse_session_ref` | A6 | `ParseSessionRef(s)` returns `SessionRef{Account, SessionID}` | `parseSessionRef(s)` returns `SessionRef` | `parse_session_ref(s)` returns `SessionRef(account, session_id)` |
| format a session reference (pure; case result `{ref}`) | `format_session_ref` | A6 | `FormatSessionRef(account, sessionID)` | `formatSessionRef(account, sessionId)` | `format_session_ref(account, session_id)` |
| find a session in every account, or in the given ones (`scan: false` leaves the transcripts closed; case result `{entries}`; the libraries return the list) | `locate_session` | B4 | `LocateSession(in, id, references...)`, `LocateSessionWith(in, id, LocateOptions{References, Accounts, NoScan})` return `[]SessionLocation`; no account given is all | `locateSession(in, id, accounts?, {scan})` returns `SessionLocation[]` | `locate_session(inp, id, accounts=None, scan=True)` returns `list[SessionLocation]` |
| where a session is, which account goes on with it, in which directory, and whether it runs (`status`, over every copy), or null (`lastOn` is the stored `configDir`, `on` binds to an account) | `find_session` | B4 | `FindSession(in, id, FindSessionOptions{LastOn, On, OnAccount, NoLogins})` returns `*FoundSession` | `findSession(in, id, {lastOn, on, logins})` | `find_session(inp, id, last_on=None, on=..., logins=True)`; `on` is a reference or an account object, and `None` is no account, not one that was left out |
| sessions of a project in every account (case result `{sessions}`; the libraries return the list) | `sessions_for_all` | B4 | `SessionsForAll(in, cwd)` returns `[]AccountSession` | `sessionsForAll(in, cwd)` returns `AccountSession[]` | `sessions_for_all(in, cwd)` returns `list[AccountSession]` |
| the sessions of every project in every account (result `{sessions, unread}`) | `all_sessions` | B4 | `AllSessions(in)` returns `*AllSessionsResult{Sessions []AccountSession, Unread []string}` | `allSessions(in)` | `all_sessions(inp)` |
| whether to ask before an account goes on with a conversation, and how it is resumed (the account is a reference or an account object) | `organizations_of` | B8 | `OrganizationsOf(in, session, ref)`, `OrganizationsFor(in, session, account)` return `*Organizations` | `organizationsOf(in, session, account)` | `organizations_of(inp, session, account)`; `from` is `from_` |
| plan a hop of a session to another account (case result: the plan; read only) | `plan_move` | B8 | `PlanMove(in, ref, to)` returns `*MovePlan` (`LoginsDiffer` and `CrossesOrg` are `Tri`, marshalled as `true`, `false` or `"unknown"`) | `planMove(in, ref, to)` returns `MovePlan` | `plan_move(inp, ref, to)` returns `MovePlan`; `from` is `from_` |
| hop a session: handover with fast-forward, then write a hop record (case result `{hop, copied, skipped, resume}`, and `kept` when not empty) | `move_session` | B8 | `MoveSession(in, ref, to, MoveOptions{Force})` returns `*MoveResult` | `moveSession(in, ref, to, {force})` returns `MoveResult` | `move_session(inp, ref, to, force=False)` returns `MoveResult` |
| hop records that start or end at a session, each with `file` (case result `{hops}`; the libraries return the list of records as written) | `hops_of` | B8 | `HopsOf(in, ref)` returns `[]map[string]any` | `hopsOf(in, ref)` returns `StoredHop[]` | `hops_of(inp, ref)` returns `list[dict]` |
| ancestry of a session, oldest first (case result `{entries}`; the libraries return the list) | `ancestors` | B8 | `Ancestors(in, ref)` returns `[]Ancestor` | `ancestors(in, ref)` returns `Ancestor[]` | `ancestors(inp, ref)` returns `list[Ancestor]` |
| limit entries from a status line payload (pure, never fails; case result `{entries}`, the libraries return the list) | `limit_from_status_line` | B5 | `LimitFromStatusLine(payload, now)` returns `[]LimitEntry` | `limitFromStatusLine(payload, now)` returns `LimitInput[]` | `limit_from_status_line(payload, now)` returns `list[LimitEntry]` |
| limit entries from cached usage (pure; the result of `usage` or null) | `limit_from_usage` | B5 | `LimitFromUsage(usage, now)` returns `[]LimitEntry` | `limitFromUsage(usage, now)` returns `LimitInput[]` | `limit_from_usage(usage, now)` returns `list[LimitEntry]` |
| all or some accounts to look in, each directory once, as `detect` describes them (`logins: false` leaves out the logins; case result `{accounts}`; the libraries return the list) | `select_accounts` | B1 | `SelectAccounts(in, names, DetectOptions{NoLogins})` returns `[]DetectedAccount`; `nil` is all | `selectAccounts(in, names?, {logins})` returns `DetectedAccount[]` | `select_accounts(inp, names=None, logins=True)` returns `list[DetectedAccount]` |
| read the validated spec file | `spec_file` | A3 | `SpecFile(in, name)` | `specFile(in, name)` | `spec_file(in, name)` |
| merge keys into the spec file | `update_spec_file` | A3 | `UpdateSpecFile(in, name, patch)` | `updateSpecFile(in, name, patch)` | `update_spec_file(in, name, patch)` |
| claim a directory | `claim` | A3 | `Claim(in, name, dir)` | `claim(in, name, dir)` | `claim(in, name, dir)` |
| release a directory | `unclaim` | A3 | `Unclaim(in, name, dir)` | `unclaim(in, name, dir)` | `unclaim(in, name, dir)` |
| slot state | `slot` | B7 | `Slot(in)` | `slot(in)` | `slot(in)` |
| adopt slot (`force`, `exemptPids`; named account only) | `adopt` | B7 | `Adopt(in, name, opts)` with `SlotOptions{Force, ExemptPids}` | `adopt(in, name, opts)` with `{force, exemptPids}` | `adopt(in, name, force=False, exempt_pids=())` |
| activate slot (`force`, `exemptPids`; named account only) | `activate` | B7 | `Activate(in, name, opts)` with `SlotOptions{Force, ExemptPids}` | `activate(in, name, opts)` with `{force, exemptPids}` | `activate(in, name, force=False, exempt_pids=())` |

Go note: `MarkLimited` takes a typed `LimitEntry` (`Window string`, `Model *string`, `Until time.Time`,
`Reason`, `UpdatedBy string`) instead of a map; the runner converts the case's entry. `until` is written as
RFC 3339 UTC. Where PARITY names `...For(in, res)`, TypeScript and Python may also keep accepting a resolution in
`identity`/`usage`.

**An account in place of a name** (case args `detect` and `at`, B1). The argument is an account from `detect`, `selectAccounts` or
`accountAt`, or a resolution. In Go it is an
`AccountPlace`, which `DetectedAccount`, `*DetectedAccount` and `*Resolution` are, and each operation has a function of its own: `LoginFor`,
`IdentityFor`, `UsageFor`, `CredentialsFor`, `LimitsFor`, `AvailableFor`, `AvailableAtFor`, `MarkLimitedFor`, `ClearLimitedFor`,
`LiveSessionsFor`, `SessionOfPidFor`, `CredentialLocationsFor` and `SessionsForAccount`. In TypeScript and Python the operation itself takes it where it takes a name. `locateSession` takes them in its list: `LocateOptions.Accounts` in Go, mixed with references in `accounts` in
TypeScript and Python.

**The time.** `available`, `available_at`, `pick`, `pick_from`, `next_in_pool` and `next_from` take no `now` in Python. They use
`Inputs.clock`. Go and TypeScript take it as an argument.

Errors are one type per language carrying `code`, `message`, `path` (`Error`, `MultiAccountError`,
`MultiAccountError`). `code` strings are the spec's, identical in all three, and every unexpected
filesystem error surfaces as `IO_ERROR`, never as a raw platform error. Results use the field
names of the case files (`configDir`, `launchEnv`, `aliasOf`, ...) in each language's JSON mapping
(Go struct tags, TS object keys, Python dataclass fields in snake_case, serialised back to the
camelCase names by the conformance runner).

New result fields since spec v0.1: `resolve` returns `applied`, `candidates` and `globalConfig`; `handover_session`
returns `skipped`; the marker parser returns `candidates` and kind `list`; process table entries may carry
`procStartFt` or `lookupError` (a failed lookup, status `unknown`); the case format allows `contentBase64` file entries. `resolve` warnings include `CANDIDATE_UNAVAILABLE`; `pick_from`/`next_from` skip unusable candidates; `usage` returns `windows` and `stale`; `DESTINATION_BLOCKED` is a new error; file `mtime` may carry
milliseconds; `limits`, `available_at`, `pool_members`, `session_of_pid`, `project_slug`, `sessions_for`, `spec_file`,
`update_spec_file`, `claim` and `unclaim` are new suite ops. `credentials` is now a suite op and
never returns the refresh token.
Since spec v0.3: `identity` returns `accountUuid` and nulls every value that is not a string;
`parse_session_ref`, `format_session_ref`, `locate_session`, `sessions_for_all`, `limit_from_status_line` and
`limit_from_usage` are new suite ops; `handover_session` takes `fastForward` and `SESSION_DIVERGED` is
a new error; `INVALID_SESSION_REF` is a new error; `adopt` and `activate` take `exemptPids`; `plan_move`, `move_session`, `hops_of` and `ancestors` (B8) are new suite ops.
Since spec v0.4: every `name` argument is a reference; `home` is in the results of `resolve`, `discover`, `select_accounts`, `slot`,
`adopt`, `activate`, `create`, `locate_session` and `sessions_for_all`, and in hop records of managed homes;
`resolve_reference`, `homes`, `add_alias`, `rename_alias`, `remove_alias`, `confirm_login` and `login` are new suite ops; `publish_usage` takes `login`; `select_accounts`
returns `login`; `identity` returns `emailAddress`, `organizationName` and `organizationUuid`; limits are kept per login;
`plan_move` returns `loginsDiffer`; `usage` returns `limits`; `mark_limited` takes `resolve`.
Since spec v0.5: `detect`, `account_at`, `launch_env`, `apply_env` and `config_dir_key` are new suite ops; `discover`, `homes`, `select_accounts`,
`locate_session` and `sessions_for_all` leave out directories that Claude Code has not used; `locate_session` takes `accounts`; `cwd` can be
`null`; the operations on the data of one account take `detect` or `at`; `CONFIG_DIR_REDIRECTED` has a `target`; `select_accounts` returns
the accounts of `detect`. In Go the type `LaunchEnv` is now `EnvDelta`, and `Inputs.Cwd` is empty when
the working directory is gone.
Since spec v0.6: `find_session`, `organizations_of`, `account_of_process` and `account_of_hook` are new suite ops; every `state` is `gone` or `unreadable` in place of
`missing` and `dangling`, which are no values any more; the warning `ACCOUNT_UNAVAILABLE` has a `state`; `CONFIG_DIR_REDIRECTED` is an error too, with a `target`; `plan_move` returns
`reason`, `from` and `to`; process table entries may carry `env`.

## Rules

- **Behaviour parity is the contract; naming is idiomatic.** A capability missing in one library is a parity break.
- **Two rules the cases do not cover**, so each library needs its own test of them: the order of `warnings` (A4), which the runner does not
  compare, and the 64 MiB limit on files read as JSON (A3).
- **Everything is an explicit input.** The core never reads process globals, the real clock, the real filesystem or the real process table; only the `from_process` wrapper does.
- **Constants and data come from the spec**, never re-derived per library: error and warning codes, `spec/reserved.json`, the name grammar (full match), the env variable names.
- **Empty lists are `[]`**, never null or nil, at every result surface (`warnings`, `overriddenBy`, `ignoredMarkers`, `unset`, `accounts`, `limits`, `copied`, `skipped`, `candidates`, `sessions`, `hops`, `entries`).
- **No network I/O, no credential rewriting, no token refresh** in any library.
- **Lock retry is the library's choice but must be bounded**; giving up is `LOCK_BUSY` (the suite pins the immediate form).
- **NFC is Unicode 16.0** in every library, with bundled tables (A2); a runtime warning does not suffice.
- Run [`/check-parity`](.claude/skills/check-parity/SKILL.md) (or `conformance/run.sh`) before merging any change that touches a library, the spec or the cases.
