# Design: accounts, homes and aliases

Status: implemented for v0.4.0. SPEC.md is the authority; this file says why it is as it is.

SPEC.md was split after this was written. The sections A1 to B9 that are named here are now in [docs/REFERENCE.md](../docs/REFERENCE.md).

## Why

SPEC.md uses one word, account, for a directory named `~/.claude-<name>`. The name is the path, so it cannot be
changed without moving the directory, and there is no good way to say "this real account". What we want:

1. A real account has one true reference, and every operation takes it.
2. Names are labels: several per account, renamed at any time.
3. The data has a fixed location that a rename never touches.
4. `~/.claude-<name>` still works for people, scripts and other tools. It is already the common convention: Claude
   Code's documentation uses `~/.claude-work` as its example, and other multi account tools use the same pattern.
5. Existing directories count as they are, with no required migration.

## Model

| Term | What it is | Changes |
|---|---|---|
| **Account** | Who is signed in: `{accountUuid, organizationUuid}`, Claude Code's own ids. The API calls it `login`. | Never |
| **Home** | One Claude Code config directory: sessions, settings, credentials | Its path is fixed. Its account can change by signing in. |
| **Alias** | A local name for a home, `~/.claude-<alias>` | Any time, for a managed home |

An account can have several homes, for separate histories. A home has one account at a time, or none before sign-in
or when an API key replaces the login. An alias reaches an account only through a home.

## Layout

On Linux:

```
~/.local/share/claude-code-multi-account/homes/
    h.7f3a9c2e41b0/        a managed home
~/.claude-work        -> <homes>/h.7f3a9c2e41b0
~/.claude-caterflow   -> <homes>/h.7f3a9c2e41b0
~/.claude-personal/        a plain home, as today
```

| Kind | What | Names | Launched with `CLAUDE_CONFIG_DIR` |
|---|---|---|---|
| `managed` | A directory `h.<id>` in the homes directory | A home id, and any number of aliases | The real directory |
| `plain` | Every other `~/.claude-<name>`, also a link to another place | Its name, which is fixed | `~/.claude-<name>`, as today |
| `default` | `~/.claude` | `default` | Unset. When it links to a managed home it is an alias of that home. |

- **Home id:** `h.` and 12 random lower-case hex digits, which is the directory's name. It has no meaning and no
  file in the home repeats it. The account ids are not used as the name: they are unknown until sign-in, can change, and
  can be shared by two homes.
- **Plain homes have no id.** Their name cannot change, so it already is a stable reference.
- **Recognising a managed home** reads one link and no file: the target is absolute and lexically normal, and ends in
  `claude-code-multi-account/homes/h.<id>`. A link to a link is not managed. Links to the same directory are grouped first,
  and the group is managed when any of them is.
- **Homes directory:** `claude-code-multi-account/homes` in the data directory below. On Linux it is used to create homes and
  to list those without an alias. Resolving an alias there follows its link, so it does not depend on `XDG_*`. Directories
  are 0700.

### Where aliases live

| System | An alias is | Homes and aliases are in |
|---|---|---|
| Linux | A link `~/.claude-<alias>` | `$XDG_DATA_HOME` or `~/.local/share` |
| macOS | A file `aliases/<alias>` beside `homes/`, holding the home id on one line | `~/.local/share` |
| Windows | A junction `~/.claude-<alias>`, which needs no extra rights | `%LOCALAPPDATA%` |

On macOS a link in the home directory is a trap. The keychain item is named by the text of `CLAUDE_CONFIG_DIR`, so
starting a home by a link, as the documentation's example and every 0.3 tool do, is a second login beside the first, with
one global config describing both. Without the link there is only one path to start a managed home by. The path is fixed,
so by the same rule a rename keeps the login. On Windows the login is a file in the directory, as on Linux, so links are safe.

The cost is that tools without this spec do not see managed homes on macOS. Whoever wants the link there can ask for it
(`addAlias` with `link`). It costs one more sign-in, with the same account, for each link that is used. That number does not
grow with use: a link that is renamed needs a new sign-in, and nothing else does.
Every operation, reference form and library call is the same on all three. Only the storage of an alias differs. A plain home
`~/.claude-<name>` with the name of an alias is `ALIAS_CONFLICT` when the name is used, and `create` and `addAlias` refuse to
make one.

## References

Everything that takes an account name takes a reference:

| Form | Example | Means |
|---|---|---|
| Alias or name | `work`, `default` | The home behind it |
| Home id | `h.7f3a9c2e41b0` | That managed home |
| Full account | `<uuid>.<uuid>` | The homes signed in to it |
| Account id | `<uuid>` | The same, if all of them are in one organization |

- A UUID here is exactly 8-4-4-4-12 hex digits, compared exactly. A login whose ids look different has no account form.
  A name has at most 32 characters and no dot, so no string fits two forms. One that fits none is `INVALID_NAME`.
- An account form does not match a home whose settings replace the login.
- No home matches: `ACCOUNT_NOT_FOUND`. An account id in several organizations: `REFERENCE_AMBIGUOUS`.

What happens when an account form matches several homes:

| Operation | Result |
|---|---|
| `limits`, `available`, `availableAt`, `markLimited`, `clearLimited` | Works: stored by account |
| `usage` | Works: the published report, else the freshest cache among the homes |
| `publishUsage` | Takes a login, as in v0.4. Needs no home. |
| `selectAccounts` | All of them |
| `parseSessionRef` | Accepts it. The operation then uses the one home that holds the session. |
| Launch, claims, spec file, identity, credentials, live sessions, handover and move targets, slot, marker, env | `REFERENCE_AMBIGUOUS`, with the homes listed |

Nothing is picked silently, and there is no preferred home. `SAME_ACCOUNT` means the same home.

`resolveReference(ref)` returns `{homes, login}` and replaces `accountsWithLogin`, which was never published. `homes()`
returns every home as `{id, kind, launch, aliases, login, expectedLogin, state}`. `list()` stays, one entry per name.
Every result that carries a name also gets `home`, the id or `null`. The name shown for a home with several aliases is the
first by name, as today, and the existing `label` is for display text.

### What gets stored

| Where | Reference |
|---|---|
| Limits, usage reports | The account. Already so in v0.4. |
| Claims, pool, priority | None needed: they are in the home's own spec file |
| Marker files written by a tool | The home id, or the name of a plain home, with the alias as a comment. The full account when the user wants one that works on other machines. |
| `CLAUDE_CODE_MULTI_ACCOUNT` | Unset for a managed home: `CLAUDE_CONFIG_DIR` already holds the id. 0.3 tools reject every other form, and an alias would conflict after a rename. |
| Hop records | `home` is added and matched when present. Records without it match by name, as today. |

## Aliases

For managed homes only. For another home they fail with `HOME_NOT_MANAGED`, and `ccma` offers to move it.

| Operation | Effect | Refused when |
|---|---|---|
| `addAlias(ref, alias)` | A new link (or alias file) with the home's existing path | Any entry has the name, or it is invalid or reserved |
| `renameAlias(old, new)` | Adds the new link, then removes the old | As above |
| `removeAlias(alias)` | Removes the link | It is the last one |

- An interrupted rename leaves both aliases, never none.
- On Linux only links are removed, with `unlink(2)`, which refuses a real directory. A language's general remove call may not.
- The caller makes sure that no process runs with the old link as `CLAUDE_CONFIG_DIR`, since its next write would create a
  new directory there. Tools that follow this spec launch by the real path and are not affected. `ccma` gets a process
  class for this and refuses.
- An old name in a script or a handwritten marker stops working, which is an error and not another account. If the
  name is given to another home later, they follow it. Add an alias instead of renaming to keep the old one.

`create(name)` makes a managed home and its first alias.

## When someone signs in to another account

A claim or marker must not start billing someone else because the home was signed in to another account. The spec file
gets one optional key, `login`, with the two ids the home is meant for. The file's `version` stays 1.

`resolve()` compares it with the current login, for the bound home only and only when a claim or marker decided:

| Current login | Result |
|---|---|
| Nothing recorded, equal, signed out, or replaced by settings | Fine |
| The global config cannot be read | Warning `LOGIN_UNKNOWN` |
| Different | Error `LOGIN_MISMATCH` |

- A later entry of a marker list, and a member of a pool, is skipped with a warning instead.
- A reference that a person typed, or `CLAUDE_CONFIG_DIR`, gives a warning. Starting the home anyway is how one signs in
  again, so `ccma` asks, and refuses without a terminal.
- `confirmLogin(ref)`, by name or home id, records the current login. `ccma` does it at the first launch with a login, so
  the check works without setup.
- It trusts the global config, which is what Claude Code says about its login, and reads no credential.

## The slot

`~/.claude` links straight to the managed home, and `~/.claude.json` to the `.claude.json` in it. It is then one more alias, and no
rename touches it. `slot()` also returns the home, and `activate` takes any reference to one home. `adopt` makes `~/.claude`
a managed home.

A slot that still goes through `~/.claude-<name>` works as today. Moving that home repoints it under the slot lock. 0.3 tools
report the new form as `broken` and refuse to switch it, which is safe.

## Moving a plain home

This is about the directory of an account, once. Moving a conversation to another account (`ccma move`) is something else and
only needs that conversation to be closed.

Optional, and needed only for aliases. It is a command of `ccma`, not of the libraries: it needs an atomic swap that not every
language has, and rewriting settings is a tool's job. The spec describes the result and this procedure:

1. Refuse while any Claude Code process of the user runs. Session records cannot prove that none does.
2. Refuse when the homes directory is on another filesystem.
3. Create a link at `<homes>/h.<id>` that points to that same path, then swap it with the directory in one
   `renameat2(RENAME_EXCHANGE)`. The old name is never missing, and a crash leaves either the old state or the new one.
   Without support for the swap, refuse.
   macOS and Windows have no such swap: the directory is renamed and then gets its alias. Stopping in between leaves a home
   without a name, which is listed by its id and can be given its name back. On macOS the user signs in once more, because the
   path changes.
4. Rewrite absolute paths to the old name in `settings.json` and `plugins/*.json`, after a backup, as `ccma setup` does. A path
   that was missed still works through the alias. Before an alias is removed, `ccma` lists what still mentions it.

## What changes in SPEC.md

| Part | Change |
|---|---|
| A1, A2 | The three terms, kinds of home, launch path, reference forms, homes directory |
| A3 | `login`, `confirmLogin`, alias operations |
| A4 | References in markers and `CLAUDE_CODE_MULTI_ACCOUNT`, the managed path as canonical, `alias-path` for a link to one, `home` in the result, the login check |
| A5 | Only creating and listing homes reads `XDG_DATA_HOME` |
| A6, B2 to B8 | References by the table above |
| B1 | `env` reads one link and is no longer pure |
| B7 | The slot links to a managed home |
| Codes | `ALIAS_CONFLICT`, `REFERENCE_AMBIGUOUS`, `HOME_NOT_MANAGED`, `LOGIN_MISMATCH`, `LOGIN_UNKNOWN` |

With `trustRepoMarkers`, a repository can name an account by its ids without guessing a local name. The option stays off by
default, and the spec says so there.

## Compatibility

- Plain homes only: nothing changes.
- `~/.claude` on macOS keeps its login in the keychain without a path, so it stays a plain home and there is no slot to switch,
  as today. Side by side accounts, claims and moving conversations do not need the slot.
- 0.3 tools see a managed home as a linked account. Launched either way it is the same login on Linux.
- 0.3 tools give an error for a marker with a new form. It never selects another account.

## Alternatives

- **Directories named by the account ids.** See home id above.
- **Aliases listed in spec files, no links.** Other tools could not follow them, and every lookup would read every file.
- **A central registry.** A file to find, lock and keep true. The links are the registry.
- **Links named by account id.** Must be updated on every sign-in, which Claude Code does without telling us.
- **Ids for plain homes.** Finding one means reading every spec file, and a copied directory has the same id.

## Evidence

| Claim | How it is known |
|---|---|
| Claude Code accepts both a link and its target as `CLAUDE_CONFIG_DIR` | Run on 2.1.353, Linux, signed out |
| Linux keeps the login in the directory | SPEC.md, verified on Linux |
| The swap is atomic and leaves the old name as a link | `renameat2` run on btrfs; atomic by its contract |
| `unlink` refuses a real directory | Run on Linux |
| 0.3 rejects a home id in `CLAUDE_CODE_MULTI_ACCOUNT` | Read in `go/v0.3.0` |
| The macOS keychain item is named by the path | SPEC.md, verified on 2.1.282. What follows for aliases is not tested. |

## macOS and Windows

The libraries compile for both, and so does `ccma`, on amd64 and arm64. What was missing when this was designed:

| Missing | Needed for |
|---|---|
| Listing processes and reading their `CLAUDE_CONFIG_DIR` | `ccma use`, `setup`, `move-home` and alias renames. Without it they refuse. |
| The keychain formula and pid markers, run on a real macOS | Trusting the login and live session results |
| Junctions, file replacement and locks, run on a real Windows | The same |

`ccma` now lists processes on both. GitHub's hosted macOS and Windows machines run the tests of the libraries and of `ccma`.
They cannot sign in to Claude, so one sign-in, rename and restart on a real Mac remains a check by hand.

## Order of work

1. SPEC.md and conformance cases: references, managed homes, aliases, login check, slot.
2. The Go library, then TypeScript and Python, until all cases agree.
3. `ccma`: references everywhere, `ccma alias add|rename|remove`, `ccma confirm`, `ccma move-home`, status by account.
4. Tests on hosted macOS and Windows machines, and the process list for both.
5. An audit of the code, then publish 0.4.0. A system where the tests do not pass is called experimental in the README.
