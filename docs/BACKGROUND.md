# Background

Why the spec is as it is, which behaviour of Claude Code it relies on, and what others do. Nothing here is a rule. The rules are in
[SPEC.md](../SPEC.md). Ids such as A1 and B7 are sections of the [reference](REFERENCE.md).

- [What this is](#what-this-is)
- [Why this and not the alternatives](#why-this-and-not-the-alternatives)
- [Claude Code behaviour the spec relies on](#claude-code-behaviour-the-spec-relies-on)
- [Prior art](#prior-art)

## What this is

It is a standard plus libraries, not a tool. A switcher built on it lives in its own repository, `claude-code-multi-account`.

Everything about one account lives in that account's own directory or in the directory being worked in, so it reads as part of Claude Code
and not as something installed next to it. The few records that span accounts live in the OS's per-user config and state directories (B1).

Everything is namespaced under `claude-code-multi-account`, so the names cannot be mistaken for those of other multi account tools. The
environment variables sit inside Claude Code's own `CLAUDE_CODE_` prefix by choice. A collision is unlikely and accepted.

## Why this and not the alternatives

- **A config file listing arbitrary folder paths**, such as custom directories (A1). Every tool must find and parse the file before
  it can do anything, a name means nothing without it, and the file needs a home. The natural home,
  `~/.claude`, is the very directory being abstracted over, so any other location makes the scheme
  feel like a tool rather than part of Claude Code. Symlinks give the same flexibility with no file. Managed homes (A2) use
  them that way: the links are the registry. Only macOS needs small files instead.
- **The managed homes as the only place to look.** Whoever followed Anthropic's documentation, `CLAUDE_CONFIG_DIR=~/.claude-work`, would
  lose their second account. So the entries in the home directory decide, and a managed home adds to them.
- **Every `~/.claude-<name>` as an account**, as before v0.5.0. Other tools keep their data under such names, and a machine with one
  account then looks like it has several.
- **A setting that says how a machine is set up.** Nobody would set it on a standard machine. The accounts that are found say enough.
- **The directory named by the login's ids.** They are unknown before sign-in, change when someone else signs in, and two homes can
  have the same ones.
- **A base-directory setting** that moves all accounts at once. Every tool must see the same
  setting, and it cannot place one account differently from the rest.
- **Swapping credentials in place in one `~/.claude`** (what cswap and CCSwitcher do). Only one
  account can be live at a time, per-directory accounts need the tool as a wrapper, history,
  settings and projects are shared whether wanted or not, and the tool must defend against refresh
  token rotation on every switch (cswap holds Claude Code's own lockfiles and classifies every live
  credential before backing it up). Making plain `claude` follow a switch without rewriting
  credentials is possible only where the login lives in a file; B7 offers exactly that and no
  more.
- **No folder of its own at all**, as before v0.3.0. Records about one account still live in it,
  but a hop (B8) involves two accounts and belongs in neither, so Part B uses the OS's per-user
  config and state directories (B1). In Part A only creating and listing homes, and a reference by home id or account, read the
  data directory, so resolving a name never depends on `XDG_*` variables, and the B7 slot lock stays next to `~/.claude`, which it protects.
- **Env vars outside the `CLAUDE_CODE_` prefix**, as before v0.3.0 (`CLAUDE_MULTI_ACCOUNT`). Other
  tools also say "multi account", so the full product name is the clearer namespace. Claude Code
  could in principle adopt the same variable; the suffix makes that unlikely.

## Claude Code behaviour the spec relies on

### 2.1.282 and 2.1.292

Verified on 2.1.282 (macOS arm64, 2026-09-25) and 2.1.292 (Linux x86-64, 2026-10-06 and 2026-10-07).

- Config home formula and verbatim handling of `CLAUDE_CONFIG_DIR` (A1). `claude` reads only
  `CLAUDE_CONFIG_DIR`; it sets `CLAUDECODE=1` for its child processes.
- macOS keychain service `Claude Code${OAUTH_FILE_SUFFIX}-credentials`, plus
  `-<sha256(config home)[:8]>` only when `CLAUDE_CONFIG_DIR` is set; account `$USER` with the
  fallback above.
- Linux credential storage is the plaintext file only; the store selector is fixed to `"file"`.
  `CLAUDE_SECURESTORAGE_CONFIG_DIR` defined-but-empty selects `~/.claude`.
- `.credentials.json` is opened with `O_NOFOLLOW`; `.claude.json` is written through a symlink,
  one hop, atomically at the target.
- `$HOME/.claude.json` vs `<config home>/.claude.json` asymmetry (including
  `CLAUDE_CONFIG_DIR=$HOME/.claude` using `~/.claude/.claude.json`), the `-custom-oauth` suffix, and
  legacy `.config.json` precedence.
- Hard-coded `homedir()/.claude` paths listed in A1.
- Session registry `sessions/<pid>.json` with `pid`, `sessionId` (which changes when the
  conversation changes), `procStart` or `procStartFt`, `pidDomain` and `kind`; Claude Code's own
  liveness test is `kill(pid, 0)` plus the start marker. The `pidDomain` and `procStart` formulas
  in B3 are read from the Linux build (2.1.292) and checked against live files there; the macOS and
  Windows variants are read from the same code and not run. Not every process is registered (B3).
- Transcripts record `credential_org`. The login can also be replaced by `ANTHROPIC_AUTH_TOKEN`,
  the `CLAUDE_CODE_USE_*` variables and `ANTHROPIC_PROFILE` (A1).
- The cached usage shape and its rules (written at most every 60 s, ignored when older than one hour or
  for another account), the `sessionId` field of `sessions/<pid>.json`, and the project folder rule
  of B4 (`replace(/[^a-zA-Z0-9]/g, "-")`, 200 character limit, hash suffix) are read from the 2.1.292
  bundle; the session fields are also seen in live files.
- Cleanup tolerates a symlinked config root but refuses symlinked subdirectories, which supports
  relocation by link. Linking `projects/` and the other session folders between accounts is
  therefore never safe (B9).

### 2.1.353

Verified on 2.1.353 (Linux x86-64, 2026-12-20 and 2026-12-21), from the bundle and by live tests:

- Transcripts carry `session-owner` records (`accountUuid`, `organizationUuid`, `via`,
  `sessionId`) and `derived-from` records (`v: 1`, `sessions: [{type: "claude_code_session", id,
  via}]`, with `via` seen as `clear`, `compact`, `resume`, `fork`, `branch` and `subprocess`).
- With `--print`, resuming a session whose owner is another account fails unless `--allow-account-switch` (same
  id; the owner records keep the original account and a `credential_org` record for the new
  organization is appended) or `--fork-session` (a new id owned by the new account) is given. The
  message warns that the other organization's admins may be able to read the history. Both keep
  the full context; the source files are not touched. This was seen with real logins. With made-up ones
  it does not happen ([below](#hooks-the-status-line-and-who-a-session-belongs-to)), so when exactly it refuses is not known.
- A linked `CLAUDE.md`, `skills/<name>`, `agents/` and `commands/` load when the link target is
  inside the home directory (checked at project level); a target in the system temp directory
  does not.
- The status line payload's `rate_limits.five_hour` and `rate_limits.seven_day` carry
  `used_percentage` (0 to 100) and `resets_at` (Unix epoch seconds); the `StopFailure` hook
  reports `error: "rate_limit"` without a reset time (documented). Claude Code resumes a running
  session by itself when its usage limit resets.
- The global config's `knownAccounts` maps `accountUuid` to `{emailAddress, organizations: {organizationUuid:
  name}}`: Claude Code too treats one account as having several organizations. A tool can use it to describe a
  login that is not the current one. The usage cache names only the `accountUuid`.

### 2.1.355

Verified on 2.1.355 (Linux x86-64, 2026-12-22):

- An empty `CLAUDE_CONFIG_DIR` is treated as unset.
- With `CLAUDE_CONFIG_DIR` in the `env` of an account's own `settings.json`, sessions go to that directory and the global config stays
  where it was.
- A `projects` that is a link, and a project folder that is one, are followed: `claude -p` writes the transcript through it, and
  `--continue` and `--resume <id>` find it there. Not tried for `file-history`, `session-env` and `tasks`.
- The project folder is named after the real path of the directory that Claude Code is started in, also with `PWD` set to a link to it and
  below a link. A name in decomposed Unicode is taken as stored.
- A project folder can hold no transcript, only `memory`.

### 2.1.356

Verified on 2.1.356 (Linux x86-64, 2026-12-22), with `claude auth status` in an empty home directory:

- What [A4](REFERENCE.md#reading-settingsjson) says about reading `settings.json`, and that a value in its `env` goes before that of
  the environment.
- A key or token of only blanks (A4, Trimming) leaves the login in use, one of the characters that are not blanks replaces it. The same
  for a switch with them around it. A helper of only blanks replaces the login.
- `CLAUDE_SECURESTORAGE_CONFIG_DIR` in the settings: which credentials are read, with three directories signed in.
- The six `CLAUDE_CODE_USE_*` of A1, each from the environment and from the settings, on and off, and with a login there. The program was
  searched for others: `CLAUDE_CODE_USE_GATEWAY` and `CLAUDE_CODE_USE_GATEWAY_AUTH` alone, or with `ANTHROPIC_BASE_URL`, leave the login
  in use.
- With `CLAUDE_CONFIG_DIR` in that `env`, the credentials are read from that directory, while the account that is shown comes from the
  global config that stayed where it was. A number, `true`, `null` or an object gives a directory with that name in the working
  directory.

### 2.1.357

Verified on 2.1.357 (Linux x86-64, 2026-12-23), with one session of a real login that was copied to an account with another one:

- `--allow-account-switch` only works with `--print`, as `claude --help` says of 2.1.353 and 2.1.357.
- An interactive `claude --resume <id>` shows the conversation and below it, in place of the input box, "This session belongs to another account", with
  Exit Claude Code (preselected), Change login, and Copy to the new login and continue. The same with `--allow-account-switch` and with `--fork-session`.
- After Copy and a second question, where Go Back is preselected, it goes on in a copy with **a new session id** beside the first file. The copy has the new login in
  `session-owner`, the first id in `derived-from`, and a `credential_org` of both organizations. The first file stays under the old login.
- The copy resumes without a question.
- Exit adds a few lines to the transcript. So a file that nobody went on with can still differ from the one that it was copied from.

### A switch under a running session

Measured on 2.1.357 (Linux x86-64, 2026-12-23), for `accountOfProcess` (B3).

**Method.** An interactive session in an empty home directory, in a sandbox with its own processes and no network, that talks to a stand-in
for the API on the same machine. `~/.claude` and `~/.claude.json` are links to managed home A, as in the slot (B7). The session is started
as plain `claude`. While it runs, both links are changed to B, later back to A, and to B again. All files of both homes were listed after
each step. This was done with an API key, and with two made-up logins, one in each home. A third run had `CLAUDE_CONFIG_DIR` set to the
path of A.

| Moment | What was seen, started as plain `claude` |
|---|---|
| Before the switch | All of its files are in A: the record `sessions/<pid>.json`, the transcript, `history.jsonl` and the global config |
| Directly after it, and 20 seconds idle | Nothing is written, in A or B |
| The next message | It goes out with the login of B. A new transcript **with the same session id** starts in B and has only the new lines. The old one stays in A as it was. `history.jsonl` and the global config of B are written |
| A shell command | `shell-snapshots`, and later `file-history` and `session-env`, are in B |
| The record | It stays in A and is not written again. None is made in B |
| `/clear` | The new conversation is in B. The record in A still has the old session id |
| Back to A, next message | It goes to A, with the login of A. The record is written again, and still has the old session id |
| `/exit` while the link leads to B | The record stays behind in A |

- With `CLAUDE_CONFIG_DIR` set to the path of A, everything stays in A, the record gets the new session id at `/clear`, and is removed at
  the end.
- The environment of the process has no `CLAUDE_CONFIG_DIR` when it was not set, and nothing else that names the account. Those that it starts
  get `CLAUDE_CODE_SESSION_ID` and `CLAUDE_PID`, and no directory.
- It keeps no file in either home open, so open files tell nothing.

So a live record shows where a session was when it started, not where it is now. After a switch, a conversation can be in two accounts,
each with a part.

**Not measured,** since it needs a real login: whether the servers accept the next message of a session under the other login, and what a
token that is refreshed during a switch does. Remote sessions and macOS, where the login is in the keychain, were not tried either.
`accountOfProcess` does not know of any of these. It answers for them as for any other process, and on macOS by the record alone
([What is not seen](REFERENCE.md#what-is-not-seen)).

### Hooks, the status line and who a session belongs to

Measured on 2.1.357 (Linux x86-64, 2026-12-23), for `accountOfHook` (B3), `organizationsOf` (B8) and `findSession` (B4).

**Method.** As for the switch above: an empty home directory in a sandbox without a network, a stand-in for the API on the same machine, made-up
logins and keys, and no variable of the caller. The stand-in was reached in two ways: by `ANTHROPIC_BASE_URL`, and as `api.anthropic.com` itself, with a
certificate that only the sandbox trusts. It gave the headers for limits and for the organization, and a profile. Hooks for `SessionStart`,
`UserPromptSubmit`, `Stop` and `SessionEnd` and a status line wrote down their payload and environment. Sessions ran with `-p` and interactively.

**What a hook and a status line get**

- `transcript_path` is the config home **as text**, then `/projects/<folder>/<session id>.jsonl`. Without `CLAUDE_CONFIG_DIR` it begins with
  `~/.claude`, written out, also when that is a link. With it, it begins with the value as it was given, also when that is a link.
- After a switch of `~/.claude` under the session it stays the same, before and after the next message. So the path says where the session writes
  now, and not where its last answer came from. `/clear` changes only the id.
- `rate_limits` is only in the payload of the status line, only with a login, and only after the first answer. With `ANTHROPIC_API_KEY` or an
  `apiKeyHelper` it is absent. **Directly after a switch it still has the limits of the account before**, until the next answer.
- They have the environment that Claude Code was started with, plus `CLAUDECODE`, `CLAUDE_PID` (the pid of Claude Code), `CLAUDE_CODE_SESSION_ID` and
  `CLAUDE_PROJECT_DIR`, plus the `env` of the settings. `CLAUDE_CONFIG_DIR`, `CLAUDE_SECURESTORAGE_CONFIG_DIR` and keys are among them. An
  `apiKeyHelper` is not visible there.
- With `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`, `CLAUDE_CONFIG_DIR`, `CLAUDE_SECURESTORAGE_CONFIG_DIR` and the keys are taken out. `CLAUDE_PID`
  and `CLAUDE_CODE_USE_BEDROCK` stay.

**`CLAUDE_CONFIG_DIR` in the `env` of `~/.claude/settings.json`**

- `claude --resume <id>` finds a session in the directory that the settings name, and not one that is still in `~/.claude`. The credentials are read in
  that directory, and the global config stays `~/.claude.json`.
- Hooks and the status line have the variable and a `transcript_path` in that directory. Those that run are the ones in the `settings.json` of
  **that** directory. With none there, those of `~/.claude` did not run.

**What a transcript says about who it belongs to**

| Session | Lines |
|---|---|
| Begun with a login | `session-owner` with its account and organization |
| Then resumed in the same directory, signed in to another account, or as the same person in another organization, and back again | The first `session-owner` is written again now and then, always with the first login, also after messages under another. Nothing names the other |
| Begun with a key, a token, `apiKeyHelper` or Bedrock | Neither `session-owner` nor `credential_org` |
| Begun with a key, resumed with a login | `session-owner` with that login, as if all of it had gone there |
| Begun with a login, resumed with a key | Nothing about the key |

**In real transcripts** of one machine (2026-12-23; only these lines were counted): 5,662 transcripts of two accounts in two organizations have 40,628 `session-owner` lines and
not one `credential_org`. `session-owner` is written again and again, and within a file it always names the same owner. The one transcript that had been moved still names the old
owner. It is not known whether it went on after the move. So `organizationsOf` cannot count on Claude Code to say that a session went on in another organization, and goes by the hop
record as well.

So the last line about an organization does not say where the session last went, and no line at all says that a key was used.

**Not measured, since it needs a real login.** No `credential_org` was written in any of these runs, and a plain `--resume` was never refused, on
2.1.357 and with `-p` on 2.1.353. The texts of the refusal are in the program, so it is probably switched on by the servers. It is therefore not
known whether `credential_org` is written again when a session returns to an earlier organization, and whether the refusal ends once
messages were sent under the new login. The rules take the safe side: only the set of organizations seen is used on the same account and not
their order (B8), and the flag for the refusal is given after the user was asked or agreed to a move, however late.

### Known caveats, not relied on

- A Claude Console sign-in without an API key is stored outside the config directory (documented), so separate
  directories do not keep two of those apart.
- Some SDK and resume paths trim `CLAUDE_CONFIG_DIR`, so "never trimmed" is not universal.
  Canonical paths have nothing to trim.
- Some background-daemon behaviour is disabled when `CLAUDE_CONFIG_DIR` is set, so named accounts
  can behave slightly differently from `default`.
- `claude --cloud` refuses to sync a project inside or linked from the config dir; do not relocate
  an account into a project tree.
- `ANTHROPIC_CONFIG_DIR` is not a switch for Claude Code's own state. If it or `ANTHROPIC_PROFILE`
  ever becomes a config-dir switch, this spec should follow it.

## Prior art

Informative. All of it was read on 2026-12-22.

**Anthropic's documentation.** ["Log in with multiple accounts"](https://code.claude.com/docs/en/authentication) says to "give each account
its own configuration directory", and shows

```sh
alias claude-work='CLAUDE_CONFIG_DIR=~/.claude-work claude'
```

The entry for `CLAUDE_CONFIG_DIR` in the [environment variables](https://code.claude.com/docs/en/env-vars) has the same example. The name is
an example and not a rule, and Claude Code does not look for such directories. It is still the closest thing to an official layout, so this
spec builds on it.

| Where the accounts are | Who |
|---|---|
| `~/.claude-<name>` | [ccaccounts](https://github.com/cafercangundogdu/ccaccounts), [claude-multiprofile](https://github.com/jmdarre-v/claude-multiprofile), [ccam](https://github.com/dody87/ccam), whose `~/.claude` is a link to the active one |
| `~/.claude-switch/profiles/` | [claude-switch](https://github.com/hoangvu12/claude-switch) |
| `~/.claude-profiles/` | [claude-profile-manager](https://github.com/JakubKontra/claude-profile-manager) |
| `~/.clauth/` | [clauth](https://github.com/umuplus/clauth) |
| `~/.ccm/profiles/` | [claude-multi-account](https://github.com/CarlosTheory/claude-multi-account) |

- Programs that look for `~/.claude-<name>` have a rule each. [claude-usage-tracker](https://github.com/jackherizsmith/claude-usage-tracker)
  wants a signed-in token, [claude-monitor](https://github.com/ssccio/claude-monitor) a `projects` directory, and ccam nothing at all.
- The same pattern is used for something else by [claude-mem](https://github.com/thedotmack/claude-mem) (`~/.claude-mem`) and
  [claude-squad](https://github.com/smtg-ai/claude-squad) (`~/.claude-squad`). Hence the evidence rule (A2).

A managed home is an addition to this layout. Its links keep the documented shell alias and the programs above working. Accounts kept
elsewhere are not looked for. A program that is started on one still finds it, as the `current` of `detect`.
