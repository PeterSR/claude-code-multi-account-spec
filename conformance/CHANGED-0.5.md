# Cases changed for 0.5

2985 cases, 1204 of them new. 215 of the 1781 earlier ones changed: 201 of `discover`, `homes`, `locate_session`, `select_accounts` and
`sessions_for_all`, five of `resolve`, four of `env`, and five of `sessions_for` and `handover_session` (all below). None was removed, and seven have a new name. The cases of the other operations still use empty directories as accounts, which shows that an account that is named is not
checked.

| Operation | Changed |
|---|---|
| `discover` | 98 |
| `resolve` | 5 |
| `env` | 4 |
| `homes` | 5 |
| `locate_session` | 69 |
| `select_accounts` | 17 |
| `sessions_for_all` | 12 |
| `sessions_for` | 3 |
| `handover_session` | 2 |

`a2-discover-marker-file-in-home`, one of the changed `discover` cases, also lost its `NOT_A_DIRECTORY`: the marker file in the home
directory is not reported any more.

A listing case with an empty `~/.claude-<name>` in it got a global config there also when it expects nothing from that directory. Otherwise it would
pass for the wrong reason.

## Which case covers what

The new tables are in `conformance/gen/gen_v5.py`. A `*` stands for the rest of several names.

| Capability (REFERENCE.md A1) | `managed` | `plain` | `default` | `custom` |
|---|---|---|---|---|
| Find | `a2-detect-documented-and-managed` | `a2-detect-documented` | `a2-detect-one` | `a2-account-at-custom`, `a2-detect-own-place` |
| Read sessions | `a2-kind-sessions-managed` | `a2-kind-sessions-plain` | `a2-kind-sessions-default` | `b1-account-at-sessions-for`, `b1-account-at-live-sessions` |
| Launch | `b1-launch-name-managed` | `b1-launch-name` | `b1-launch-name-default` | `b1-launch-config-dir-custom`, `a2-account-at-custom` |
| Login | `b2-home-login-id` | `a2-detect-documented` | `a2-detect-one` | `b1-account-at-login`, `b1-account-at-identity`, `b1-account-at-credentials` |
| Usage | `a2-kind-usage-managed` | `a2-kind-usage-plain` | `a2-kind-usage-default` | `b1-account-at-usage` |
| Limits | `a2-kind-limit-managed` | `a2-kind-limit-plain` | `a2-kind-limit-default` | `b1-account-at-limits`, `b1-account-at-*-limited`, `b1-account-at-available*` |
| Claims, making the spec file | `a2-kind-claim-managed` | `a2-kind-claim-plain` | `a2-kind-claim-default` | `a2-kind-custom-claim` |
| Bound by a claim | `b1-launch-claim-managed` | `b1-launch-claim` | `b1-launch-claim-default` | `a2-kind-custom-claim-in-file` |
| Bound by a marker | `a4-home-marker-*`, `b1-launch-pool-managed` | `b1-launch-marker` | `b1-launch-slot-by-marker`, `a4-marker-default-*` | `a2-kind-custom-marker` |
| Pools | `b1-launch-pool-managed` | `b1-launch-pool` | `b1-launch-pool-default` | `a2-kind-custom-pool` |
| Move a session | `b8-home-move-alias` | `b8-move-first-hop` | `b8-move-from-default`, `b8-move-to-default` | `a2-kind-custom-move-*`, `a2-kind-custom-handover-*` |
| Slot | `b7-home-activate-alias` | `b7-home-activate-plain` | `b7-adopt-linux`, `b7-activate-default-invalid-name` | `a2-kind-custom-slot` |
| Several names | `a2-alias-add`, `a2-alias-remove` | `a2-alias-add-plain`, `a2-alias-remove-plain`, by hand `a2-homes-plain-links` | `a2-alias-add-default`, `a2-alias-remove-default` | `a2-kind-custom-alias` |
| Rename | `a2-alias-rename` | `a2-alias-rename-plain` | `a2-alias-rename-only-default` | `a2-kind-custom-rename` |
| An id | `a2-ref-id`, `a2-key-alias` | `a2-key-directory`, `a2-homes` | `a2-homes` | `a2-account-at-custom` |

| Row of `launchEnv` (REFERENCE.md B1) | Cases `b1-launch-*` |
|---|---|
| An error of `resolve` | `error-*`, `cwd-gone-two` |
| `CLAUDE_CONFIG_DIR` | `config-dir*`, `home-closed-config-dir` |
| The slot | `slot*`, `hook-slot` |
| A name, a marker, a claim | `name*`, `marker*`, `claim*`, `linked-claim`, `linked-name` |
| A pool | `pool*`, `linked-pool`, `hook-pool` |
| Nothing | `nothing*`, `linked-nothing`, `hook-nothing`, `cwd-gone` |

| Section 6 of the plan | Cases |
|---|---|
| The four machines | `a2-detect-one`, `a2-detect-documented*`, `a2-detect-own-place`, `a2-detect-nothing`; `b1-launch-nothing`, `b1-launch-name*`, `b1-launch-config-dir-custom`, `b1-launch-nothing-new-machine` |
| Other tools, a new empty directory | `a2-detect-other-tools`, `a2-detect-empty-named`, `b1-launch-name-empty-directory` |
| `~/.claude` linked to a plain account | `a2-detect-linked*`, `b1-launch-linked*`, `b2-login-linked-*`, `b6-pick-linked-limited`, `a4-linked-login-mismatch` |
| `CLAUDE_CONFIG_DIR` | `a2-detect-devcontainer*`, `a2-detect-config-dir-*` |
| Only named accounts | `a2-detect-only-named`, `b1-launch-nothing-default-unused` |
| Dangling, unreadable, missing drive | `a2-detect-dangling*`, `a2-detect-closed*`, `b1-launch-nothing-missing-drive`, `a4-closed-*` |
| Unreadable home directory | `a2-detect-home-closed*`, `a2-detect-home-unlistable*`, `b1-launch-home-closed*` |
| Deleted working directory | `a2-detect-cwd-gone`, `b1-launch-cwd-gone*`, `a4-cwd-gone*` |
| Custom OAuth names | `a2-detect-evidence-custom-oauth`, `a2-detect-default-custom-oauth` |
| A hook's variables | `b1-launch-hook-*` |
| Names that do not fit | `a2-detect-upper-case`, `a2-detect-unusable-*`, `a2-discover-names-not-usable` |
| A home without a name | `a2-detect-unnamed-home`, `a2-detect-config-dir-unnamed-home`, `a2-detect-slot-unnamed` |
| Accounts as arguments | `b1-account-*` |
| `key` | `a2-key-*`, and on a real Windows file system `go/osfs_windows_test.go` |

| Rule | Cases |
|---|---|
| `~/.claude-default` is no account named `default` | `a2-detect-*named-default`, `a2-discover-directory-named-default`, `a4-claim-directory-named-default`, `b1-launch-pool-directory-named-default` |
| Warnings of a pool member | `b1-launch-pool-login-unknown`, `b1-launch-pool-reserved`, `b1-launch-pool-settings` |
| An account that only plain `claude` has used, by every way to start it | `b1-env-linked*`, `a4-linked-*`, `b1-launch-linked*` |
| `NAME_NOT_USABLE` only for what is not listed | `a2-detect-config-dir-unusable-name`, `a2-detect-upper-case-link-to-unusable` |
| A directory once | `a2-detect-unnamed-home-is-link`, `a2-detect-two-ids-one-directory`, `a2-homes-one-directory`, `a2-detect-upper-case-twice` |
| `default` in `detect` | `a2-detect-linked-unnamed-home-own-config`, `b2-login-linked-unnamed-home` |
| `launchEnv` and `globalConfig` of one result | `a4-config-dir-*`, `a4-linked-config-dir` |
| Credential locations of an account that only plain `claude` has used | `b1-cred-*linked*` |
| `default` is no new name | `*-default-not-reserved` |
| A link to a home without a name | `a2-detect-config-dir-link-to-unnamed-home` |
| Custom directories in order | `a2-detect-custom-order` |
| A closed home by its id after a lookup by account | `a4-home-marker-list-closed-home` |

| Section 8 of the plan | Cases |
|---|---|
| One description of an account | `b1-select-accounts-*`, and `TestOneDescription` in `go/setup_test.go`, which compares the operations on many machines |
| `accountAt` | `a2-account-at-*` |
| What cannot be listed | `*-unlistable*`, `a2-detect-home-closed*`, `a2-detect-homes-*` |
| `CONFIG_DIR_MISSING` | `a2-detect-config-dir-missing`, `-relative`, `-dangling`, `-loop`, `-file`, `-under-file`, `a2-detect-devcontainer-missing` |
| `applyEnv` on a list | `b1-apply-env-win32-drive`, and `TestApplyEnvForExec` in Go |
| `CONFIG_DIR_REDIRECTED` with its `target` | `*redirected*` |
| A link makes a custom directory a plain account | `*-custom-linked*` |

| Section 9 of the plan (`conformance/gen/gen_v6.py`) | Cases |
|---|---|
| A name that follows `~/.claude` | `*-follows*`, and on a real file system `go/follow_test.go`, which also tries many machines |
| Searching in the accounts of `detect` | `b4-locate-everywhere*`, `b4-sessions-for-all-everywhere*`, `*-homes-unlistable`, `*-nothing-used`, `b4-locate-slot-home-without-name`, `b4-locate-closed-account`, `a2-kind-custom-locate` |
| Account objects and `scan` | `b4-locate-account-object*`, `b4-locate-scan`, `b4-locate-no-scan*` |
| `record`, `sessionOfPid` | `b3-records*`, `b1-account-live-sessions-records`, `b1-account-*session-of-pid*` |
| `state` | `a2-account-at-state-*`, and every other `account_at` case |
| `default` of `detect` | `a2-detect-default-*`, and every other `detect` case |
| `credentialLocations` of an account object | `b1-account-credential-locations-*` |
| Keys of what is not there | `a2-key-loop-of-two`, `a2-key-below-loop`, `a2-key-dead-relative-link`, `a2-key-dots-behind-link` |
| Directories that cannot be looked into or are no directory | `a2-detect-home-is-file`, `b7-*-unsearchable`, `a4-marker-list-home-unlistable` |
| A home in the slot without a name, one directory by two paths | `a4-env-id-slot-home-without-name`, `b6-next-from-slot-home-without-name`, `a2-detect-config-dir-same-inode` |

| What cannot be looked at (`conformance/gen/gen_v7.py`) | Cases |
|---|---|
| Handover and move (B4) | `b4-handover-source-*`, `b4-handover-destination-*`, `b4-handover-folder-closed-on-both-sides`, `b4-handover-linked-parent-closed`, `b4-ff-source-file-history-closed`, `b8-plan-*-closed*`, `b8-move-*-closed*`, and on a real file system `go/closed_test.go` |
| Sessions before something is changed (B3) | `*-session-record-*`, `*-sessions-closed`, `b3-closed-record` |
| A loop of links (A3) | `b4-handover-*-loop`, `b8-*-source-loop` |
| Other operations that write (A3) | `*-entry-unknown`, `b5-clear-limits-closed` |
| A level of the walk (A4) | `a4-cwd-closed-*`, `a4-level-closed-*`, `a4-marker-link-*`, `b1-launch-cwd-closed-*`, `b1-launch-level-closed` |
| One project folder under two spellings (`conformance/gen/gen_v8.py`) | `*-folder-case*`, `b4-handover-two-folders-one-there`, and with one side that ignores case `go/swap_test.go` |
| The swap | `b4-*-swap-*`, `b4-handover-old-*`, `b4-*-after-interrupted`, and with a failure at every rename `go/swap_test.go` |
| Never behind a link of the destination | `b4-handover-behind-linked-*` |
| `planMove` with sessions that cannot be read | `b8-plan-source-record-*`, `b8-plan-*-sessions-closed`, `b8-plan-target-record-closed` |
| An alias goes while another name cannot be looked at | `a2-alias-remove-*-unknown`, `a2-alias-rename-*-unknown`, and `go/closed_test.go` |
| The marker file in the home directory that cannot be looked at | `a2-discover-follows-marker-*`, `a2-detect-marker-closed` |
| A name that follows `~/.claude` when that is not there | `*follows-missing*`, and a switch during `detect` in `go/closed_test.go` |

| Labels, projects, what replaces a login (`conformance/gen/gen_v9.py`) | Cases |
|---|---|
| `label` | `a2-detect-label-*`, `a2-account-at-label-*`, and `go/setup_test.go`, which checks on many machines that no two are the same |
| `projectsDir` | `a2-detect-projects-dir-*` |
| `overriddenBy` of an account | `a2-detect-overridden-*`, `a2-account-at-overridden-*`, `b1-select-accounts-overridden*` |
| `accountOfFile` | `a2-account-of-file-*`. Those with `-on-p2` and `-on-home` are the same paths with another `CLAUDE_CONFIG_DIR`, and those with `-detected` the same again with an earlier result of `detect` |
| `cwd` of `sessionsFor` and `sessionsForAll` | `b4-sessions-for-cwd-*`, `b4-sessions-for-all-cwd-*` |
| `allSessions` | `b4-all-sessions-*` |
| Shared folders and links to them | `b4-all-sessions-shared*`, `b4-sessions-for-all-shared*`, `b4-locate-shared`, `b4-locate-linked-*`, `b8-ancestors-linked`, and on a real file system `go/shared_test.go` |
| `SOURCE_BLOCKED` | `b4-handover-source-linked-*`, `b4-handover-both-linked`, `b4-handover-destination-linked-to-source`, `b8-plan-source-linked*`, `b8-plan-both-linked`, `b8-move-source-linked` |
| `kept` | None can make it happen. By hand `TestKept` and `TestLineAddedToTheOldCopy` in `go/swap_test.go` |

| Locks (`conformance/gen/gen_v10.py`) | Cases |
|---|---|
| The slot lock for what is written in `~/.claude` | `a3-slot-lock-*`. That it helps is by hand: `TestWritersOfDefaultDuringASwitch` in `go/meanwhile_test.go` |
| A home directory that is not writable | `a3-slot-lock-*home-unwritable*`, `b7-adopt-home-unwritable`, `b7-activate-home-unwritable`, by hand `TestNoSlotLock`, `TestSwitchOutsideASandbox` |
| Taking over a stale lock | `a3-takeover-*`, by hand `TestTakeoverTwiceAtOnce` |
| A first look that fails | `b7-first-look-*`, by hand `TestActivateManyAtOnce` |
| What `adopt` has moved, a name taken meanwhile, one bound for all locks | By hand `TestAdoptThatStandsStill`, `TestNameTakenMeanwhile`, `TestLinkOfAnAliasTakenMeanwhile`, `TestLockWaitIsForAll` |

| What does not switch off the check of the login (`conformance/gen/gen_v12.py`) | Cases |
|---|---|
| An invalid spec file of the account that was chosen | `a4-login-spec-*`, `b1-launch-spec-invalid-*`, `b6-*-spec-invalid*`, `a2-detect-spec-invalid*`, the path by hand in `TestLoginWarningPaths` |
| Values in the `env` of `settings.json` that are no string, and which value goes first | `b1-env-settings-value-*`, `b1-env-settings-wins*`, `b1-env-settings-clear`, `b1-launch-settings-*` |
| A `settings.json` that Claude Code ignores, and one that it reads all the same | `b1-env-settings-helper-*`, `b1-env-settings-env-*`, `b1-env-settings-byte-order-mark*`, `b1-env-settings-utf-16`, `b1-env-settings-invalid-utf-8` |
| What depends on it | `a4-login-replaced-by-number`, `a4-login-settings-*ignored`, `a2-ref-account-*-by-number`, `a2-ref-account-settings-ignored`, `b5-login-replaced-number`, `b5-login-replaced-ignored`, `a2-detect-settings-number` |
| The other providers | `b1-env-settings-provider*`, `b1-env-settings-gateway`, `a4-login-replaced-by-provider`, `b1-launch-provider`, `b5-login-replaced-provider`. The four changed cases of `env`, `b1-env-clear-auth-overrides*` and `b1-env-settings-env-key-survives-clear`, have the three new names in `unset` |
| Blanks | `b1-env-settings-trim-*`, `b1-env-settings-value-*space`, `a4-login-blank-token`, `b5-login-replaced-blank` |
| `CLAUDE_SECURESTORAGE_CONFIG_DIR` in the settings | `b1-env-settings-credentials-*`, `b1-launch-credentials*`, `*replaced-by-credentials`, `a4-login-credentials-own`, `a2-detect-settings-credentials`, `b5-login-replaced-credentials` |
| `CONFIG_DIR_REDIRECTED` for a value that is no string | `a2-detect-redirected-*`. It is then written as a code, without a `target` |

## Account objects and links to projects

Every case with a result of `detect`, `account_at` and `select_accounts` has the new fields `label`, `projectsDir` and `overriddenBy`, and
`label` in `unavailable`. Every session of `sessions_for_all` has `slug` and `transcriptPath`. These cases changed in another way:

| Case | Reason |
|---|---|
| `b4-sessions-for-linked-projects-dir`, `b4-sessions-for-linked-slug` | A linked `projects` and a linked project folder are followed, so the session is listed |
| `b4-sessions-for-all-linked-parents` | The same. The linked transcript is still not listed |
| `b4-locate-linked-projects-dir`, `b4-locate-linked-slug-dir` | The same for `locate_session` |
| `b4-sessions-for-win32-style-cwd` | A path of Windows is not absolute on Linux. It is a case of win32 now |
| `b4-handover-source-linked-project-only` | `SOURCE_BLOCKED` with the link, not `SESSION_NOT_FOUND` |
| `b4-handover-source-linked-project` | The same. Before, the other files of the session were copied without its transcript, which cannot be resumed |

### Sessions behind links, counted and moved

| What | Cases |
|---|---|
| `projects` of one account that is a project folder of another | `b4-all-sessions-projects-in-projects`, `b4-all-sessions-folder-as-projects` |
| A linked folder in shared `projects` | `a2-account-of-file-shared-linked-folder*` |
| A newer copy behind a link, and an older one, one of the same time and a link to the same folder | `b4-handover-source-*-behind-link`, `b4-handover-source-link-to-own-folder`, `b8-plan-source-newer-*`, `b8-move-source-newer-*`, `b8-plan-homes-*` |
| What is behind a link cannot be looked at | `b4-handover-source-closed-*`, `b8-plan-source-closed-*`, `b8-move-source-closed-*` |
| The plan gives the errors of the move | `b8-plan-target-linked-*`, `b8-plan-target-unpaired*`, `b8-plan-target-prefix-closed` |
| One entry for a file in each account | `b4-locate-folder-before-link`, `b4-locate-two-links`, `b4-locate-shared-folder-each-account` |

### New names

These seven said the opposite of what they expect now. The cases are the same ones.

| In 0.4 | Now |
|---|---|
| `b4-sessions-for-linked-projects-dir-empty` | `b4-sessions-for-linked-projects-dir` |
| `b4-sessions-for-linked-slug-empty` | `b4-sessions-for-linked-slug` |
| `b4-sessions-for-all-skips-linked-parents-and-transcripts` | `b4-sessions-for-all-linked-parents` |
| `b4-locate-linked-projects-dir-skipped` | `b4-locate-linked-projects-dir` |
| `b4-locate-linked-slug-dir-skipped` | `b4-locate-linked-slug-dir` |
| `b4-handover-source-linked-project-only-not-found` | `b4-handover-source-linked-project-only` |
| `b4-handover-source-linked-project-skipped` | `b4-handover-source-linked-project` |

## Cases new in 0.5 that section 9 changed

None of these was in 0.4. A library that was built against them has to follow.

| Operation | Changed | What |
|---|---|---|
| `detect` | 130 | Only the new field `default` |
| `account_at` | 38 | Only the new field `state` |
| `sessions_for_all` | 1 | Only the new field `configDir` |
| `locate_session` | 7 | `configDir` in the entries. `a2-kind-custom-locate` finds the session now, since this runs on that directory |

## Changed cases

### `resolve`

| Case | Reason |
|---|---|
| `a4-claim-alias-group-named-represents` | `~/.claude` links to `~/.claude-work`, which has no global config of its own: `globalConfig` and `launchEnv` are now those of `default` |
| `a4-config-dir-default-via-config-dir` | `launchEnv` sets `CLAUDE_CONFIG_DIR` to the value: without it Claude Code would read `~/.claude.json`, and `globalConfig` is `~/.claude/.claude.json` |
| `a4-env-config-dir-multi-default-agree` | The same |
| `a4-claim-unreadable-cwd-skipped` | The working directory cannot be looked at: the warning `CWD_UNAVAILABLE`, since there is one account |
| `a4-walk-unreadable-dir-no-error` | The same |

### `discover`

| Case | Reason |
|---|---|
| `a2-discover-alias-inode` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-alias-named-represents-default` | A plain account gets a global config, so that it is still listed; `hasGlobalConfig` is true |
| `a2-discover-alias-rep-is-first-named` | A plain account gets a global config, so that it is still listed; `hasGlobalConfig` is true |
| `a2-discover-alias-symlink` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-alias-three` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-case-exact-darwin` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-chain-40-hops` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-chain-41-hops` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-ci-darwin-link-case` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-custom-oauth-suffix` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-dangling` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-default-dir-present` | A plain account gets a global config, so that it is still listed; `hasGlobalConfig` is true |
| `a2-discover-default-global-in-home` | A plain account gets a global config, so that it is still listed; `hasGlobalConfig` is true |
| `a2-discover-empty-home` | Expects nothing: Claude Code has not been used there |
| `a2-discover-file-not-account` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-has-spec-and-global` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-ignores-non-matching` | A plain account gets a global config, so that it is still listed; `hasGlobalConfig` is true |
| `a2-discover-junction-dangling-win32` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-junction-win32` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-legacy-config-json` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-link-loop` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-link-to-file` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-marker-file-in-home` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-missing-home` | Expects nothing: Claude Code has not been used there |
| `a2-discover-relative-symlink` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-reserved-later` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-reserved-warning` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-same-inode-different-dev` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-sorted` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-symlink-to-dir` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-discover-unreadable` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-discover-win32-stored-case` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-aliases` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-bad-id-no-prefix` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-bad-id-other` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-bad-id-short` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-bad-id-upper` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-bad-parent` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-dangling` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-conflict-dir` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-conflict-link` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file-and-link` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file-dangling` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file-empty` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file-spaces` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file-text` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-file-unreadable` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-ignored` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-link` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-darwin-sorted` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-elsewhere` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-link` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-link-to-link` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-linux-no-files` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-only-link-to-link` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-relative-link` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-target-normalised` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed; `hasGlobalConfig` is true |
| `a2-home-unnamed-not-listed` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-win32` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-home-win32-no-files` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-dangling-link` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-depth-100-valid` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-depth-101-invalid` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-directories-dot-relative` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-directories-non-string` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-directories-not-array` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-directories-relative` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-directories-tilde-alone` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-directories-tilde-user` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-empty-directories` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-empty-file` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-full-unknown-keys` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-invalid-json` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-invalid-reported-others-listed` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-invalid-utf8` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-is-directory` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-link-to-directory` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-linux-tilde-backslash-invalid` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-minimal` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-2pow53` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-bool` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-fraction` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-integer-valued-float` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-max-safe` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-min-safe` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-overflow` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-priority-string` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-symlink-to-file` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-top-level-array` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-unreadable` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-utf8-multibyte-valid` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-version-2` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-version-missing` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-version-string` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-win32-drive-claim-valid` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-win32-forward-slash-root-invalid` | Gets a `~/.claude`, so that `default` is still listed |
| `a3-spec-win32-tilde-backslash-valid` | Gets a `~/.claude`, so that `default` is still listed |

### `homes`

| Case | Reason |
|---|---|
| `a2-homes-bad-spec` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-homes-darwin` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-homes-none` | Expects nothing: Claude Code has not been used there |
| `a2-homes-other-entries` | Gets a `~/.claude`, so that `default` is still listed |
| `a2-homes-plain-links` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |

### `locate_session`

Every entry also has `configDir`. What else changed:

| Case | Reason |
|---|---|
| `b4-locate-alias-symlink-representative-is-first-name` | A plain account gets a global config, so that it is still listed |
| `b4-locate-basic` | A plain account gets a global config, so that it is still listed |
| `b4-locate-crlf-lines` | A plain account gets a global config, so that it is still listed |
| `b4-locate-cwd-equal-slug-other-spelling` | A plain account gets a global config, so that it is still listed |
| `b4-locate-cwd-first-matching-wins` | A plain account gets a global config, so that it is still listed |
| `b4-locate-cwd-nested-not-read` | A plain account gets a global config, so that it is still listed |
| `b4-locate-cwd-on-any-line-type` | A plain account gets a global config, so that it is still listed |
| `b4-locate-cwd-slug-mismatch-is-null` | A plain account gets a global config, so that it is still listed |
| `b4-locate-cwd-uses-folder-slug-of-transcript` | A plain account gets a global config, so that it is still listed |
| `b4-locate-dangling-account-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-empty-transcript` | A plain account gets a global config, so that it is still listed |
| `b4-locate-equal-mtime-account-bytewise` | A plain account gets a global config, so that it is still listed |
| `b4-locate-equal-mtime-slug-bytewise` | A plain account gets a global config, so that it is still listed |
| `b4-locate-id-128-chars-ok` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-dot` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-dotdot` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-empty` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-leading-hyphen` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-newline` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-slash` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-id-too-long` | A plain account gets a global config, so that it is still listed |
| `b4-locate-invalid-utf8-line-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-line-limit-counts-bytes-kept` | A plain account gets a global config, so that it is still listed |
| `b4-locate-line-limit-counts-bytes-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-line-of-65536-bytes-is-read` | A plain account gets a global config, so that it is still listed |
| `b4-locate-line-of-65537-bytes-is-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-linked-projects-dir` | A plain account gets a global config, so that it is still listed |
| `b4-locate-linked-slug-dir` | A plain account gets a global config, so that it is still listed |
| `b4-locate-long-line-does-not-stop-the-scan` | A plain account gets a global config, so that it is still listed |
| `b4-locate-mtime-before-account-name` | A plain account gets a global config, so that it is still listed |
| `b4-locate-no-accounts-with-projects` | A plain account gets a global config, so that it is still listed |
| `b4-locate-no-match` | A plain account gets a global config, so that it is still listed |
| `b4-locate-non-object-lines-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-non-strict-json-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-not-a-directory-entry-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-only-torn-line` | A plain account gets a global config, so that it is still listed |
| `b4-locate-orgs-first-seen-order-deduplicated` | A plain account gets a global config, so that it is still listed |
| `b4-locate-orgs-non-string-ignored` | A plain account gets a global config, so that it is still listed |
| `b4-locate-other-id-not-listed` | A plain account gets a global config, so that it is still listed |
| `b4-locate-owner-is-last-line` | A plain account gets a global config, so that it is still listed |
| `b4-locate-owner-later-line-overrides-partial` | A plain account gets a global config, so that it is still listed |
| `b4-locate-owner-missing-fields-null` | A plain account gets a global config, so that it is still listed |
| `b4-locate-projects-is-a-file-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-claude-record` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-dead` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-dead-pid-reuse` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-live` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-live-beats-unknown-and-dead` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-none-other-session-record` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-none-record-without-session-id` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-none-without-record` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-per-account` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-record-in-other-account-not-counted` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-unknown` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-unknown-beats-dead` | A plain account gets a global config, so that it is still listed |
| `b4-locate-status-unknown-lookup-error` | A plain account gets a global config, so that it is still listed |
| `b4-locate-symlinked-transcript-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-torn-last-line-half-written` | A plain account gets a global config, so that it is still listed |
| `b4-locate-torn-last-line-ignored` | A plain account gets a global config, so that it is still listed |
| `b4-locate-transcript-is-a-directory-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-two-accounts-same-id-newest-first` | A plain account gets a global config, so that it is still listed |
| `b4-locate-two-slugs-one-account` | A plain account gets a global config, so that it is still listed |
| `b4-locate-type-must-match-exactly` | A plain account gets a global config, so that it is still listed |
| `b4-locate-unreadable-account-skipped` | A plain account gets a global config, so that it is still listed |
| `b4-locate-unreadable-transcript-io-error` | A plain account gets a global config, so that it is still listed |
| `b4-locate-win32` | A plain account gets a global config, so that it is still listed |
| `b4-home-locate` | Only `configDir` |
| `b4-locate-alias-slot-reported-once` | Only `configDir` |
| `b4-locate-default-account` | Only `configDir` |

### `select_accounts`

Every account in a result has the new fields `kind`, `aliases`, `key` and `launchEnv`. What else changed:

| Case | Reason |
|---|---|
| `b1-home-select-all` | Gets a `~/.claude`, so that `default` is still listed |
| `b1-home-select-refs` | Only the new fields |
| `b1-select-accounts-all-skips-not-ok` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |
| `b1-select-accounts-all` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |
| `b1-select-accounts-config-json` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-invalid-spec-file-does-not-matter` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |
| `b1-select-accounts-linked-names-count-once` | A plain account gets a global config, so that it is still listed; gets a `~/.claude`, so that `default` is still listed |
| `b1-select-accounts-login` | Gets a `~/.claude`, so that `default` is still listed |
| `b1-select-accounts-named-alias` | Only the new fields |
| `b1-select-accounts-named-dangling` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-named-duplicate` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-named-in-order` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-named-invalid` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-named-missing` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-named-none` | A plain account gets a global config, so that it is still listed |
| `b1-select-accounts-only-default` | Gets a `~/.claude`, so that `default` is still listed |
| `b1-select-accounts-slot-counts-once` | Only the new fields |

### `sessions_for_all`

Every entry also has `configDir`. What else changed:

| Case | Reason |
|---|---|
| `b4-sessions-for-all-empty` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-equal-mtime-account-then-id` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-hashed-slug` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-ignores-invalid-ids` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-merged-newest-first` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-other-cwd-not-listed` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-same-id-two-accounts` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-skips-accounts-that-are-not-ok` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-linked-parents` | A plain account gets a global config, so that it is still listed |
| `b4-sessions-for-all-symlink-alias-listed-once` | A plain account gets a global config, so that it is still listed |
| `b4-home-sessions-all` | Only `configDir` |
| `b4-sessions-for-all-alias-listed-once` | Only `configDir` |
