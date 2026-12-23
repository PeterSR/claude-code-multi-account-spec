# Open spec gaps

Gaps from earlier suites are resolved and folded into [SPEC.md](../SPEC.md) and [docs/REFERENCE.md](../docs/REFERENCE.md) (draft v0.6.0).
Section ids are those of the reference. What is left:

## Owner calls

1. **Read ops and the filesystem.** Requiring every runner to dump the fs on read ops, so `run.sh`
   can check they change nothing, needs a change in all three runners.
2. **More reserved names.** `claude-code-router` and `claude-squad` are not in `spec/reserved.json`
   until checked.
3. **Core lock wait default.** Python's core waits 0 unless set, TS waits up to 2000 ms when the clock
   has `sleep`; the wrappers agree (2 s). Pick one core default.

## Unverified facts

4. The macOS and Windows `pidDomain` and `procStart` formulas, and `procStartFt` (a FILETIME string),
   were read from the Linux 2.1.292 bundle. On Windows Claude Code does not compare two numeric
   markers exactly (it treats values on opposite sides of 3e17 as the same process, probably a
   two-unit tolerance); the spec compares exactly.
5. The Windows Credential Manager target name is unknown, so the item carries no fields.
6. The Windows part of B7 (junctions, remove-then-create, symlink probe) has not run on Windows.
7. `credentials.expired` has no safety margin; Claude Code refreshes early, so a caller wanting margin
   compares `expiresAt` itself.

## Not expressible in the case format

8. Real lock retry and lost stale-takeover races (a fake clock whose `sleep` advances time would
   make retry testable), failure injection (`adopt` rollback, a failed temp-sibling swap), the link
   probe failing (`IO_ERROR` off Windows, `SLOT_UNSUPPORTED` on it), `O_NONBLOCK` and `O_NOFOLLOW`
   source opens, unreadable `machine-id` or pid namespace inputs to the process wrapper, and
   bundled Unicode 16.0 tables on older runtimes. They need library unit tests.

## Added in v0.2.2

9. Not run on other platforms: the project folder rule and the cache and session fields were read from the
   Linux 2.1.292 bundle and live Linux files. `CLAUDE_CODE_PROJECT_DIR_NAME` overrides the project
   folder; `projectSlug` ignores it.
10. `usage` has three sources: the program's own, a published report and Claude Code's cache (B2). Claude Code's status line payload
    carries live `rate_limits`, which is none of them. A program that sees a payload can publish it as a report, or give it to
    `limitFromStatusLine` (B5).
11. `claim` compares a missing directory by normalised path only; two different spellings that become the
    same directory later are not seen as a conflict until both exist.

## Added in v0.3.0

12. A transcript `cwd` containing a lone surrogate escape (`\ud800`) may be reported differently by
    Go (its JSON decoder substitutes U+FFFD) than by TypeScript and Python. No case covers it;
    Claude Code does not write such paths.
13. Two accounts in one organization could not be tested: whether Claude Code refuses a resume on a
    different account in the same organization is inferred from the refusal text, not observed.

## Added with B8 (hops between accounts)

14. B8 says "the first `derived-from` line" without naming the key. The suite matches lines whose `type` is the
    string `derived-from`, as the other record kinds (`session-owner`, `credential_org`) are matched. The first such line
    counts even when it names no other session; later ones are ignored.
15. A `derived-from` entry is a parent only when it is an object with a string `id` that fits the session id grammar and
    differs from the current id; other entries are skipped, so the "first entry with another session id" is the first
    usable one.
16. `moveSession` returns the hop record as written in `hop`, without `file`; only `hopsOf` adds `file`. The hop file is written with
    mode `0600`, as compact JSON (no spaces) plus one newline, with a fixed key order (FORMAT.md, `moveSession`). Byte equality of
    that text across languages is only claimed for ASCII content.
17. "Directories are created as B1 says" is read as: the hops directory, the state directory and missing parents strictly
    inside `home` are created with mode 0700. A missing parent outside `home` (an `XDG_STATE_HOME` that does not exist) is not
    created and the hop fails with `IO_ERROR`, after the session was copied. Nothing is rolled back.
18. A ref may name any member of an alias group. `planMove` and `moveSession` look the session up in the group's representative and
    write representatives into the record. `hopsOf` and `ancestors` match every alias of a managed home. The names of a plain account are compared as given, so a ref with another name than the representative finds no records and `ancestors` reports it as not found.
19. `found` of an `ancestors` entry is false only for the oldest entry when its transcript is missing. The ref itself without a
    transcript but with a hop parent is therefore reported with `found: true`.
20. A hop file that vanishes between listing and reading is skipped; any other read failure, and any failure listing the hops
    directory other than `ENOENT` and `ENOTDIR`, is `IO_ERROR`. `version` must be the number 1 (`1.0` is accepted, `true` and
    `"1"` are not).
21. `moveSession` needs a clock and reads it before copying, so a missing clock leaves nothing behind.

## Added in v0.5.0

- Not run on Windows or macOS yet: `configDirKey` through a junction (`go/osfs_windows_test.go`), and the stored spelling of a path on
  macOS, which is only tested as a function on Linux.
- `sessionsFor` and `sessionsForAll` name the project folder after the real path of `cwd` (B4). That was run with Claude Code on Linux only. On
  macOS the same holds by the same rule for `/tmp`, a link to `/private/tmp`. Case does not matter there or on Windows for finding the
  folder, except for a path of more than 200 characters, where the hash depends on it: the stored spelling is used. On Windows junctions
  are followed. Whether Claude Code resolves a drive made with `subst`, or a mapped network drive, is not known.
- `accountOfFile` and `label` have not run on Windows or macOS, only in cases with those platforms.
- That Claude Code follows a linked `projects` was run on Linux with 2.1.355, not with a junction on Windows.
- `kept` (B4) needs a file that changes during the handover, which a case cannot express. Each library has its own test.
- A file system that fails in the middle of a read, and that no read blocks on a FIFO or writes, is not expressible in a case. The Go
  library has tests for both (`go/setup_test.go`).
- A custom directory whose path is in decomposed Unicode on Linux is used as given, and so is a `CLAUDE_CONFIG_DIR` in that form
  where both spellings of an account's directory are there: the library reads the raw one. Claude Code normalises
  `CLAUDE_CONFIG_DIR` to NFC, so it works in another directory than the one that is read.

## Added in v0.4.0

- A meter at its limit has not been observed in Claude Code's cache, only lower ones. Each window there also has a `locked_reason`,
  seen only as `null`, which may be a better sign of a limit than 100 percent.
- Claude Code's cache names the account but not the organization. When a directory is signed in to another organization of the
  same account, the cache could pass as fresh for up to an hour and be filed under the new login. Whether Claude Code clears
  it at sign-in is not known.
- Claude Code does not say which model ids a scope key such as `fable` covers, so nothing here maps one to the other.
- Whether Claude Code refuses a resume on the same account in another organization is not observed. `loginsDiffer` counts it
  as another login, which only adds a flag that is harmless when it is not needed.
- One project folder under two spellings is only run on the in-memory file system, not on a real macOS or Windows one.
- That Claude Code passes over `.old.` and `.tmp.` entries beside a session (B4) is not checked for `file-history`, `session-env` and
  `tasks`. Transcripts are files that end in `.jsonl`, and these do not.
- Two processes at once, and a file system that changes between two looks, cannot be expressed in a case: the second look under a lock (A3),
  the moments that remain in the swap (B4), and undoing `adopt` and `activate` (B7). Each library has its own tests for them.
- When an account's `projects` is a link and its target cannot be entered, `accountOfFile` gives a `custom` account with the state `unreadable` for
  the real path of a transcript there. A program cannot find such a path by itself, so nothing is done about it.

## Added in v0.6.0

What was left for later:

- A login that cannot be read and one that is signed out look the same in an account object: `login` is `null`. Only `markLimited` tells them apart.
- Whether a running process follows `~/.claude`, so that a tool that switches it need not find out itself.
- `findSession` does not look in the directory that the settings of an account name. It says where that is, and the caller asks again.
- `detected`, an earlier result of `detect`, as an option of every call that a program makes in a loop. Only `accountOfFile` takes it.
- On the same account, a session that went to organization A, then to B, and goes on with A signed in again is not asked about.
- The answer to a question about a session that stays in its account, when somebody changed organization there, is recorded nowhere. A move is, in its hop record.
- A hop record does not say whether something replaced the login at the time. 0.6 writes no login then. A record of 0.5 has one, and is taken at its word.
- A text for each `reason`, and what replaces the login beside `account_login_replaced`. A `name` in the warning `ACCOUNT_UNAVAILABLE`.
- One shape for `planMove` and `organizationsOf`: `crossesOrg` is `crosses`, and a plan has no `ask`.
- Whether the session of a hook follows `~/.claude`: `accountOfHook` does not say.
- `from` does not say which organizations differ. With `to` `null` a question names too many.
- `accountOfProcess` with `detected`, and with the account that the environment leads to beside `no_record`.
- Two comparisons still go by a key that is only worked out as text (a dead link with `..` in its target): the directory that settings name with that of the account, and
  `CLAUDE_SECURESTORAGE_CONFIG_DIR` with it. When the text is that of the account itself, nothing is reported. Read in the code, not seen.
- `environ` of the process table is useful by itself, and only the types show it. `record` of `liveSessions` is optional in the types with `records: true` too.
- "Is unreadable", "cannot be read now" and "the session last ran on ..., which cannot be read now" are three wordings for one thing.

What only a real login can show, or no case can express:

- What the library reads of the environment of a real process (`/proc/<pid>/environ`, the namespaces, the root directory) is not expressible in a case, and neither is a
  number that another process gets during the call. Each library needs its own tests.
- A switch of `~/.claude` under a running session was measured on Linux with made-up logins only ([BACKGROUND.md](../docs/BACKGROUND.md#a-switch-under-a-running-session)).
- `state` through a drive letter that is not there, or a mapped network drive, has only run in cases, not on Windows.
- That `/mnt` and `/media` are links on image-based Fedora is known, and was only run in cases.
- `moveSession` does not see a session that runs in a third account: it looks in the source and the target. `status` of `findSession` shows it.
- The key of a path with `..` behind a link that leads nowhere is worked out as text, since nobody can look where the link leads. With `/data/l`
  as a link to a drive that is away, `/data/l/../acc` counts as `/data/acc`. `state` says `unreadable` when such a text is the target of a link.
- A half-written line about an organization is only known by its word `session-owner` or `credential_org`. One that was cut before the end of that
  word, or that became longer than 65,536 bytes with what was written after it, is not seen, and `crosses` can then be `false`.
- An account whose settings send its sessions to a directory that is `gone` is still in `unread` of `findSession`. That nothing is there could be said.
- Whether a status line keeps the limits of the old login after somebody signs in as somebody else in the same directory. `accountOfHook` does not see that, nor a link that was switched away and
  back. A copy of the session in another account that is newer than the one here would show the second.
- That `accountOfHook` looks at the state of the account that the variable names when another one shares its `projects`, and `findSession` at a `projects` that is gone
  a moment later. `resume` of `organizationsOf` for a session that is still in the directory of an account that sends its sessions elsewhere: the operation cannot ask for it.
- When Claude Code writes `credential_org`, and when it refuses `--resume` (BACKGROUND.md). `resume` of `organizationsOf` has the flag when the user was asked or agreed to a move.
- A transcript that vanishes or closes between two looks (`unread` of `findSession`), and a process that is replaced while it is looked at. Each library has
  its own test.
- An owner line that is nested deeper than the parser of the language goes. The depth differs, and at each the answer is "not known".
- `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` was only tried with the value `1`. Any that is not empty counts here, so that `overriddenBy` is rather not known than wrong.

## Ideas for after 0.5

The interface and the rules of 0.5 are fixed. These were seen and left.

**First**, since they are about how easy the libraries are to use. They came up while the examples of the READMEs were written:

- `accountDirs(inputs)`: where a tool puts files of its own. Now a caller catches `CLAUDE_NOT_FOUND`, asks for the canonical path and leaves out `custom`.
- `selectAccount(inputs, name)`: one account. Now it is the first entry of the list of `selectAccounts`.
- `recordStatusLine(inputs, payload, updatedBy)`: record the limits of a status line in one call. Now it takes four.
- `nextFrom` that takes account objects, or nothing for every account. Now a caller makes a list of names.
- `label` in the entries of sessions. Now a caller shows `account`, or `configDir` when that is `null`.
- Go: a function that gives an `*exec.Cmd` with the environment and the terminal set, and one name for `launch.EnvDelta` and `account.LaunchEnv`.
- Python: `code` and `path` in `str(error)`. Now it is only the message.
- TypeScript: exports such as `next`, `limits`, `list` and `env` have the names that a caller would give to a variable.

From the first dashboard that uses the TypeScript library:

- `locateSession` in a poll: it took 90 to 160 ms with `scan: false`. A way to stop at the first hit, or to leave out the status.
- `locateSession` gives no account object, so a caller looks for `configDir` in what `detect` gave to start the session.
- `accountAt` that takes an earlier result of `detect`, as `accountOfFile` does.
- The type of `globalConfig` in `AccountPlace` allows `null`, and `locateSession` then says `ACCOUNT_NOT_FOUND`. To check: it does not need it.
- `detect` and `accountAt` without the account of the process itself, for a server that starts sessions of others. Now it has to take
  the variables out of its own environment.
- An empty list instead of `CLAUDE_NOT_FOUND`, as an option. Every tool with a page of its own catches that.
- The README does not show how to start Claude Code where plain `claude` was never used.

From the first status line that uses the Go library:

- When somebody moves the link `~/.claude` by hand and never sets `CLAUDE_CONFIG_DIR`, the directory that is not linked has no
  `.claude.json` and is not listed, although Claude Code has used it. To decide: whether other files in it count as use.
- `FromProcess` on Windows makes and removes a link in the home directory at every call. It could wait until the slot is asked for.

From three command line tools on the Go library:

- `current` of `detect` does not say that the session runs with `CLAUDE_SECURESTORAGE_CONFIG_DIR` in its environment, so with the login of
  another directory. The README recipe for limits looks for the variable itself since 0.5.1. `current` could report it.
- `planMove` and `moveSession` do not take a session of an account without a name, although `locateSession` gives one.
- A relative `CLAUDE_CONFIG_DIR` that exists: `detect` says `CONFIG_DIR_MISSING`, while SPEC.md, 4 calls such a path a custom directory.
- `selectAccounts` does not take the `label` or the path of an account without a name, so a tool with `--account` has its own rule.
- `selectAccounts` with a name fails with `IO_ERROR` when the home directory cannot be listed, also when `~/.claude-<name>` is there and
  can be read. It could look at that path.
- The claims of an account that cannot be read are not known, since they are stored in it. A launcher can only stop everywhere or warn.
- `loginsDiffer` of `planMove` compares with the login in `.claude.json`, also when an API key or a helper replaces it. `resume` can then lack
  `--allow-account-switch`. Not checked: what Claude Code does there.
- `overriddenBy` does not look at the settings of a project or at managed settings, which can replace the login as well.
- `planMove` answers with an error where a tool only wants to know whether another organization may read the session.
- `accountAt` of `~/.claude` gives the named account that the link leads to, not what plain `claude` uses, which is `default` of `detect`. The
  README should say so.
- The warning of a listing that failed does not say whether the home directory or the managed homes are meant, only by its path.
- `login` has no email address and no plan, so a program that shows them reads the global config itself.
- Go allows one version of a module in a program. Libraries on this one have to release before the programs that use both.
- Transcripts of subagents and sizes in `allSessions`, and a change of the environment as a line for a shell.

**The rest:**

- The message of `CONFIG_DIR_REDIRECTED` differs: Go names the directory and the other libraries do not. The `target` is the same.
- A number such as `1e999` in a limits file: Go and Python write it back, TypeScript may refuse the write.
- `availableAt` for an `until` that is past the year 9999 in UTC: Go and Python give a year of five digits; not compared with
  TypeScript.
- Under fault injection the libraries can differ: `lstat` failing on the file that `create` or `markLimited` writes or on the
  directory a move goes to, and a name that is gone just before `removeAlias` or `renameAlias` unlinks it.
- `settings.json` nested very deep: at 20,000 levels the Go library ignores it while Claude Code and the others use it.
- A lone surrogate in the `target` of `CONFIG_DIR_REDIRECTED` is U+FFFD in Go and stays one in the others.
- An argument of a type that the signatures do not allow can give a plain error of the language, not one of the library.

- On macOS, a name that follows `~/.claude` was `unreadable` once, at the moment another link was renamed over `~/.claude`. Which error
  the system gave is not known. Only a lookup was affected.
- `credentialLocations` gives the account's own places also when its settings move the credentials with `CLAUDE_SECURESTORAGE_CONFIG_DIR`.
- On macOS, the account's own directory in another spelling in `CLAUDE_SECURESTORAGE_CONFIG_DIR` may be another login. Here it counts as the same.
- A writer on `default` in the middle of an `adopt` can get a passing error: `confirmLogin` says `LOGIN_UNKNOWN`, `markLimited`
  says `STATE_FILE_INVALID`. Nothing is changed, and the next call is right.
- Claims of one directory by several accounts at the same instant can all succeed, since each takes the lock of its own file.
- A takeover of a stale lock that was itself killed, or stood still for more than 10 seconds, leaves the race that it is there to prevent.
- `detect` makes about twice as many file system calls as there are different ones, since each part looks for itself.
- A plan can succeed where the move fails with `IO_ERROR`: when a directory inside `<id>/` of the source cannot be listed. The move changes nothing
  then. Looking into the locations of the source would find it.
- `overriddenBy` does not say whether a variable or the account's `settings.json` replaced the login. A limit is recorded only in the second case
  (B5), so a caller has to look in the environment of the session itself.
- The Go tests of `unclaim` and `updateSpecFile` during a switch run only with `MULTIACCOUNT_LONG=1`, and no CI job sets it. Run it once before a release.
- An account whose settings set `CLAUDE_CONFIG_DIR` runs on the credentials in that other directory, while the check of the login and the limits use
  the global config of the account. `CONFIG_DIR_REDIRECTED` is all that says so.
- A `settings.json` with a wrong type in `permissions` or `model` is ignored by Claude Code as a whole, and still counts here. With a key or an
  `apiKeyHelper` in it, that also switches the check of the login off without a word.
- Claude Code ignores a `settings.json` of more than 2,097,152 bytes. Here it counts up to 64 MiB, with the same effect.
- `ANTHROPIC_PROFILE` with the name of a profile that does not exist counts here. `claude auth status` shows the login then.
- JSON nested 12,000 deep is read by Claude Code and not by the Go library. 9,000 is read by both.
- A value with a NUL character in the `env` of `settings.json` counts here and not in Claude Code.
- A global config with a byte order mark is read by Claude Code. Here it is one that cannot be read, so a marker gives `LOGIN_UNKNOWN` as a warning.
- A name that is a relative link to a managed directory counts as `plain`, while the slot follows a relative link.
- Loading the Go package costs about 2 ms, for the tables of NFC and large regular expressions, also in a program that hardly uses it.
- `FromProcess` on Windows makes and removes a probe link in the home directory on every call, to see whether links can be made.
- There is no cheap way to ask only for the config directory of this process.
- There is no path to show to people for a managed account: its `configDir` has only the id in it.
- From [design/v0.5-stability.md](../design/v0.5-stability.md), what needs code: `FILE_NEWER`, so that a file of a newer version is read for what is
  known and never written, `DEPRECATED` and the time that an old name keeps working, the label in the documentation of each operation, a check
  that reads change nothing, ids for the facts about Claude Code with a script that checks them, and a suite on real file systems.
