# Changelog

Ids such as A2 and B1 are sections of the [reference](docs/REFERENCE.md). In entries before v0.5.0 they mean the section of that time.

**v0.5.0 (draft)**

- The text is split in three, with no rule changed: [SPEC.md](SPEC.md) is the contract between tools, [docs/REFERENCE.md](docs/REFERENCE.md) the
  behaviour of the libraries, and [docs/BACKGROUND.md](docs/BACKGROUND.md) the reasons. The sections A1 to B9 are in the reference.
- A2: breaking: a plain directory is listed only when Claude Code or this spec has used it. `list`, `homes`, `selectAccounts` without names,
  `locateSession` and `sessionsForAll` no longer return other tools' directories, copies of `~/.claude` or empty directories. An account that
  is named still needs nothing.
- B1: breaking: `selectAccounts` returns the account objects of `detect`. The fields of 0.4 are still there.
- A2, B1: breaking: `homes`, `selectAccounts` without names, `locateSession` without accounts and `sessionsForAll` fail with
  `IO_ERROR` when the home directory cannot be listed. `list` warns.
- A2, A4, B6: breaking: a reference that cannot be followed because a directory cannot be listed is `IO_ERROR`, also in `resolve`.
  So are pools, `claim`, the alias operations, and `env` and `credentialLocations` for a name that is not found.
- A2: a directory behind a link that leads nowhere counts as one that cannot be listed. A managed home without a name whose entry is
  such a link is listed as `dangling`.
- A2: breaking: `default` is listed only when it is used, so `accounts[0]` need not be `default` and the list can be empty.
- A2: breaking: a directory without permissions is `unreadable`, and `default` has a real state. Before, such a directory of another tool made
  `resolve` fail with `SPEC_FILE_INVALID`.
- A2, A4, B1: breaking: when `~/.claude` leads to a named account without a global config of its own, operations by name read that of
  `default`, and `env` and `resolve` start it as `default`.
- A2: breaking: `~/.claude-default` is no account named `default`.
- A2: breaking: a managed home without a name whose directory is already listed is not listed again.
- A3: a file read as JSON is read up to 64 MiB.
- A4: breaking: with `CLAUDE_CONFIG_DIR` set, `launchEnv` of a result leads to the same global config as `globalConfig`. It now sets
  `CLAUDE_CONFIG_DIR` to the value where `env(name)` would read another file, as with `CLAUDE_CONFIG_DIR=$HOME/.claude` outside a slot.
- B1: `credentialLocations` of an account that only plain `claude` has used gives those of `default`.
- A1: the config dir of `default` is in NFC, as Claude Code computes it.
- A2: a marker file in the home directory is no longer reported as `NOT_A_DIRECTORY`.
- A4: `LOGIN_MISMATCH` and `LOGIN_UNKNOWN` warnings have a path. A later entry of a marker list has the spec file and the global
  config there, no longer its config dir.
- A2: `default` is refused as a new name also when the list of reserved names does not hold it.
- A4: the order of `warnings`.
- A1, A4: a key or token of only blanks replaces no login. Which characters are blanks is fixed. `CLAUDE_SECURESTORAGE_CONFIG_DIR` in
  the settings of an account replaces its login when it leads to another directory, and is then in every `overriddenBy`.
- A1, A4, B1: `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE` and `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD` replace the login too.
  `overriddenBy` lists them and `clearAuthOverrides` unsets them.
- A4: breaking: `settings.json` is read as Claude Code reads it, which `overriddenBy`, the check of the login, references by login and
  limits depend on. Numbers, `true`, `null` and others in its `env` count. A value there goes before that of the environment, also when it
  switches something off. With an `env` or `apiKeyHelper` of a wrong type the file counts as not there. A byte order mark, UTF-16LE and
  bytes that are not UTF-8 no longer hide it. `CONFIG_DIR_REDIRECTED` has no `target` for a value that is no string.
- A3, A4, B6: breaking: an invalid spec file of the account that a marker names is `SPEC_FILE_INVALID`, as for a claim. Before, it counted
  as none, and the login was not checked. For the variables and for default it is the warning `LOGIN_UNKNOWN`. `pickFrom` and `nextFrom`
  skip such an account.
- A2: breaking: a name that follows `~/.claude`, such as a link `~/.claude-current` to it, is only one more name when `~/.claude` is itself a
  link. It no longer represents an account, so claims, pools, results and new records have the real name, and `renameAlias` and
  `removeAlias` refuse it. `activate` with such a name no longer makes a loop. On macOS somebody who signed in through such a link has a
  keychain item that no name leads to any more, and signs in again.
- B4: breaking: `locateSession` without accounts and `sessionsForAll` look in the accounts of `detect`: also in managed homes without a
  name, directories like `~/.claude-clientA` and the one this process runs on. `account` can therefore be `null`, and entries have
  `configDir`. When the homes directory cannot be listed they fail with `IO_ERROR`. An entry of a managed home that is only in the slot
  has the path of the home and not `~/.claude`.
- B4, B8: fixed: loss of data. `handoverSession` with `overwrite` or `fastForward`, and `moveSession`, could delete a transcript or other
  files of the session in the destination that they never compared, when the matching directory in the source could not be read, and
  report success. They could also copy a session without its transcript. This is older than v0.5.0. Now it is `IO_ERROR` and nothing is
  changed. A closed project folder that does not matter is in `skipped`.
- B4, B8: fixed: on macOS and Windows `overwrite` and `fastForward` could delete the copy they had just made, and report success, when
  the project folder is spelled in another case in the destination (`c--Dev` and `C--Dev`). This is older than v0.5.0.
- B4, B8: fixed: a replacement that failed halfway left the destination without parts of the old copy. The old copy now steps aside
  (`.old.`) and comes back when something fails. What cannot be removed afterwards stays under that name.
- B4: `fastForward` compares twice more, after the old transcript has stepped aside and before it is removed. That leaves only a moment in
  which a line that somebody else adds is lost. B4 says which moments remain.
- B4: a parent in the destination is looked at again before anything is written below it.
- B4, B8: `handoverSession` and `moveSession` say with `kept` where an old transcript is that somebody added to during the handover.
- A2, B1: account objects have `label`, what to show to a person, `projectsDir`, where the transcripts are, and `overriddenBy`, what still
  replaces the login after their `launchEnv`. Entries of `unavailable` have `label`.
- A2: new `accountOfFile`: the account that a transcript belongs to, listed or not.
- B4: new `allSessions`: the sessions of every project in every account, with what could not be read in `unread`. `sessionsForAll` has the
  same entries, so also `slug` and `transcriptPath`.
- B4: breaking: `sessionsFor`, `sessionsForAll` and `locateSession` follow a `projects` and a project folder that are links, as Claude Code
  does. Before, they said that there are no sessions. `sessionsForAll` lists a folder that accounts share once.
- B8: breaking: `planMove` gives `DESTINATION_BLOCKED` and the other errors that the move would give. `targetHolds` is `other`, not `prefix`,
  when `to` also has a transcript under a slug where the source has none.
- B4, B8: breaking: a session that is only reachable through such a link, or whose newest copy is, is `SOURCE_BLOCKED` for `handoverSession`, `planMove` and
  `moveSession`, not `SESSION_NOT_FOUND`. This also holds when the account has other files of the session: before, those were copied
  without the transcript.
- B4: breaking: the `cwd` of `sessionsFor` and `sessionsForAll` must be absolute, and its links are followed, as Claude Code does. Before, a
  relative path, an empty one and one through a link gave an empty list.
- A2, A3, B5, B7: fixed: loss of data. Operations that take a lock decided on what they had seen before they got it. Two `adopt` at the same
  time could destroy `~/.claude.json`, and `activate` could overlook a session. This is older than v0.5.0. Two alias operations could take
  the last name of a home away. Now they look again under the lock.
- A3, B7: fixed: loss of data. A change to the spec file of `default` while the slot was switched could replace that of another
  account. It takes the slot lock too now. Two that took over one stale lock could both go on. Now that has a lock of its own, and `adopt`
  checks what it has moved. All tools on a machine need this version for it to hold.
- B7: `activate` that fails halfway puts the first link back. `adopt` that cannot undo everything says where the data is.
- B8: `sourceStatus` and `targetStatus` are at least `unknown` when the records of sessions cannot be read.
- A2: `renameAlias` and `removeAlias` say `IO_ERROR` when they cannot see whether another name goes through the one that goes. An entry
  `~/.claude-code-multi-account` that cannot be looked at is no account.
- B3, B7: fixed: `adopt`, `activate`, `handoverSession` and `moveSession` took a session whose record, or the directory with the records,
  cannot be read for no session, and could move or replace files in use. This is older than v0.5.0. Now such a record is `unknown` and
  such a directory `IO_ERROR`.
- A3: an operation that writes takes only what is missing for missing. `create`, `adopt`, `addAlias`, `renameAlias` and `clearLimited` say
  `IO_ERROR` when they cannot look.
- A4: breaking: a working directory that cannot be looked at is `CWD_UNAVAILABLE`, an error with several accounts. For a level further up
  there is the warning `MARKER_UNKNOWN`. Before, both counted as having no marker.
- A4: breaking: a marker that is a link into a closed directory is `MARKER_INVALID`, not ignored.
- A2, B1: new `detect`, `accountAt`, `configDirKey`, `launchEnv` and `applyEnv`. A tool that uses them needs nothing special for one
  account.
- B1: the operations on the data of one account take an account from `detect`, or a resolution, in place of a reference.
- A1: the kinds of account and what each can do, `custom` for setups of your own included. The entries in the home directory say which
  accounts there are.
- A2: what renaming a plain account involves. An implementation may accept it.
- A3: `claim` and the other writers create `~/.claude` when only `~/.claude.json` exists. Before, it was `IO_ERROR`.
- A4: the working directory can be gone: `CWD_UNAVAILABLE`. The process wrapper no longer fails then.
- A4: an empty `CLAUDE_CONFIG_DIR` is unset for Claude Code too.
- B4: `locateSession` takes the accounts to search, as references or account objects, and `scan: false` to leave the transcripts closed.
- B3: `liveSessions` gives the whole `record` when asked, and `sessionOfPid` takes an account object.
- B1: `credentialLocations` takes an account object, and follows its `launchEnv`.
- A4: on Windows the process wrapper finds the variables the library reads without regard to case.
- B7: `exemptPids` also covers a process that otherwise does not follow the slot.
- New codes: `SOURCE_BLOCKED`, `CLAUDE_NOT_FOUND`, `CWD_UNAVAILABLE`, `NAME_NOT_USABLE`, `CONFIG_DIR_REDIRECTED`, `CONFIG_DIR_MISSING`,
  `LISTING_FAILED`, `DEFAULT_UNUSED`, `MARKER_UNKNOWN`, and `ACCOUNT_UNAVAILABLE` as a
  warning.
- Breaking in all libraries: the type `AccountDir` is gone. `selectAccounts` returns the account objects of `detect`.
- Breaking in Python only: `credential_locations` takes `account=`, no longer `name=`.
- Breaking in Go only: the type `LaunchEnv` is `EnvDelta`, since the function has the name. `SelectAccounts` returns `DetectedAccount`,
  whose `Home` is a string, and takes options. `FS` implementations report a socket and other special files as `TypeDevice`.

**v0.4.0 (draft)**

- A1, A2: managed homes, which have a fixed place, a meaningless id and any number of aliases. New `homes`, `addAlias`,
  `renameAlias`, `removeAlias`. Plain homes work as before. On macOS an alias is a file, and a link only when asked for.
- A2: references. Every operation takes a name, a home id, or the ids of an account. New `resolveReference`.
- A2, B7: breaking: `create` and `adopt` make managed homes. `~/.claude` links straight to a managed home.
- A3, A4: a home can record the `login` it is meant for (`confirmLogin`). A marker or claim then does not start one where someone
  else is signed in.
- A4, B1: `CLAUDE_CODE_MULTI_ACCOUNT` is unset for a managed home. Results have `home`. `osDirs` returns `data`.

- A1: names locate, logins identify.
- B2: breaking: a login is `{accountUuid, organizationUuid}`. New `login`. `usageSource` and
  `publishUsage` take the login, and published reports are stored per login (`version` 2), so one person in
  two organizations no longer has one report overwrite the other. `identity` uses Claude Code's own field
  names: `emailAddress`, `organizationName` and `organizationUuid` instead of `email`, `orgName` and `orgUuid`.
- B2: `usage` returns `limits`, Claude Code's own list, which names limits of one model such as Fable's, and reports may
  carry it. Claude Code's precise percentages are used, since the others are rounded up and reached 100 too early.
- B5: breaking: limits are stored per login in the OS state directory. They no longer follow a directory that
  is signed in to another login, and directories with the same login share them. `limitFromUsage` also reads `limits`. `markLimited` takes a
  resolution too, and refuses when it cannot tell who is signed in. An account whose settings replace the login keeps its
  own limits.
- B6: `next` and `nextFrom` try accounts with another login first.
- Files of 0.3 are ignored and can be deleted: `usage/<accountUuid>.json`, and the state file of an account that has a login.
- B1: `selectAccounts` returns the `login`, and says that it lists directories.
- B8: breaking: `loginsDiffer` replaces `accountsDiffer` and also compares the organization.

**v0.3.0 (draft)**

- Breaking: every name the spec defines uses the `claude-code-multi-account` prefix. The spec file
  is `.claude-code-multi-account.json`, the state file `.claude-code-multi-account-state.json`, the
  marker file `.claude-code-multi-account`, and the env vars `CLAUDE_CODE_MULTI_ACCOUNT` and
  `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`. Old names are ignored. `code-multi-account` is reserved;
  `account` stays reserved for old markers. Launch env `unset` lists follow the new bytewise order.
- B1: `selectAccounts`, all or some accounts to look in, each login once.
- B1: `osDirs`, the per-user config and state directories for records that span accounts.
- A6: session references `<account>:<session-id>`, `parseSessionRef`, `formatSessionRef`.
- B2: `usage` takes its numbers from any provider: a function in the program, a report published for
  the whole machine with `publishUsage`, or Claude Code's cache as before. The result has `source`.
- B2: `identity` reports `accountUuid`; non-string values are `null`.
- B4: `locateSession` and `sessionsForAll` across accounts; `fastForward` for `handoverSession`.
- B5: `limitFromUsage` and `limitFromStatusLine`, two optional sources of limit entries.
- B7: `exemptPids` for `adopt` and `activate`.
- B8: hops between accounts (`planMove`, `moveSession`, `hopsOf`, `ancestors`), with the consent rule for
  moving a conversation to another organization.
- B9: what a tool must never share between accounts.
- "Relies on" gains the Claude Code 2.1.353 facts about session ownership, lineage and resuming
  under another account.

**v0.2.3 (draft)**

- No change to the spec text. The libraries moved to `go/`, `typescript/` and `python/`, and the npm
  and PyPI packages are named `claude-code-multi-account-core`.

**v0.2.2 (draft)**

- B4: a destination parent that is a link and would receive a location is `DESTINATION_BLOCKED`
  (an error, not a success with nothing copied); new helpers `projectSlug` and `sessionsFor`.
- A3: `specFile`, `updateSpecFile`, `claim`, `unclaim`. B2: `usage` gains `windows` and `stale`
  (the cache shape is now stated as written by Claude Code). B3: `sessionOfPid`. B5: `limits`,
  `availableAt`. B6: `poolMembers`.
- Case format: file `mtime` may carry milliseconds.

**v0.2.1 (draft)**

- B3: a failed process lookup is `unknown`, never `dead`; `pidDomain` parts that cannot be read are
  empty strings (`linux::pid:[...]`), the literal `linux` only off Linux and Windows.
- B4: a parent directory of a session location that is a link is never a location (not read, not
  written through), reported in `skipped`; `SESSION_EXISTS` and `overwrite` cover the union of the
  real project slugs of both accounts.
- B6: `nextFrom` treats an alias group as one account. Marker lists: only the first entry must exist;
  later unavailable entries give `CANDIDATE_UNAVAILABLE`; `pickFrom` and `nextFrom` skip candidates
  that are not usable accounts instead of failing.
- B7: a failed link probe is `IO_ERROR` off Windows. A2: NFC tables must be bundled, a runtime
  warning is not enough. A4: warning object shape, list separators are space or tab, launchers told
  an account use `env`.

**v0.2 (draft)**

- A1: global config rule for `CLAUDE_CONFIG_DIR=$HOME/.claude`, empty
  `CLAUDE_SECURESTORAGE_CONFIG_DIR`, the full list of login-replacing variables and settings,
  scope note for project and managed settings, config sharing out of scope.
- A2: alias representative is the first named account (`default` carries `aliasOf`); `list()` shape;
  `create` details; ASCII fold; NFC pinned to Unicode 16.0; junction definition.
- A3: strict UTF-8 and depth limit; `priority` range; `~\` on Windows; lazy spec file reads; lock
  named after the path as given, retry policy left to the implementation but bounded, `LOCK_BUSY`
  also for a lost takeover race; `IO_ERROR`; `os.replace`.
- A4: `CLAUDE_CODE_MULTI_ACCOUNT` alone is `applied: false` with `ENV_NOT_APPLIED`, or `ENV_CONFLICT`
  inside `claude` (`CLAUDECODE=1`); agreeing variables on a missing account report the account;
  ordered marker lists with `candidates`; new result fields `applied`, `candidates`, `globalConfig`;
  extended `overriddenBy`; strict UTF-8 markers; `ignoreHookEnv` scope; explicit pool result; error
  `path` column; new codes.
- B1: hooks apply the whole `launchEnv`; wider `clearAuthOverrides`; user name source.
- B2: `identity` and `usage` accept a resolution; `credentials` result defined, no refresh token.
- B3: exact `pidDomain` and `procStart`/`procStartFt` formulas, canonical file names, `unknown` for
  records without a start marker, best effort note.
- B4: session id grammar and `INVALID_SESSION_ID`, `SAME_ACCOUNT`, `unknown` blocks unless `force`,
  regular files only with a `skipped` list, no data loss on failure.
- B5: verbatim preservation, `STATE_FILE_INVALID`, `INVALID_ENTRY`, instants with offsets.
- B6: pool members use the representative; `pickFrom` and `nextFrom` for ordered lists.
- B7: missing `~/.claude` is `unmanaged`; relocated accounts and dangling `.claude.json` links are
  `managed`; `adopt` and `activate` take a named account only, return `slot()`, refuse on live or
  unknown sessions, validate the target, and `adopt` has a conflict check, a lock and rollback;
  Windows remove-then-create.
