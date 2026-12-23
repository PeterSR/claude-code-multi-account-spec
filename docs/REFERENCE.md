# Reference of the libraries (draft v0.6.0)

This is the exact behaviour of the Go, TypeScript and Python libraries: the operations, their options, results, errors and
warnings, and what they do in rare cases.

**[SPEC.md](../SPEC.md) is the contract** that every tool follows, with or without these libraries. This document adds to it and
does not repeat all of it. Where the two disagree, SPEC.md is right.

- You want to use a library: start with the README of the library, and look things up here.
- You write a tool without a library: SPEC.md is enough.
- You want to know why something is as it is: [BACKGROUND.md](BACKGROUND.md).

## How to read this

- **Names.** Operations and fields have one name here, written as in TypeScript. [PARITY.md](../PARITY.md) has the names in each
  language and the names that the shared cases use.
- **Section ids.** The ids A1 to A6 and B1 to B9 are permanent, since code, tests and cases refer to them. A is about storing and
  addressing accounts. B is the building blocks: each stands alone, and a tool uses any, all or none of them. "Step 2" is a step
  of the section it is written in, or of the one named with it.
- **`name` in a signature** is any reference to an account ([References](#references)), and mostly an account object can take its
  place ([Accounts as arguments](#accounts-as-arguments)).
- **The account gate.** Every operation of B1 to B9 that takes an account applies it. It is `INVALID_NAME` for what is not a
  reference, then `ACCOUNT_NOT_FOUND`, `ACCOUNT_UNAVAILABLE`, `ALIAS_CONFLICT` or `REFERENCE_AMBIGUOUS` when the reference does
  not lead to an account with the state `ok`. `default` is always present.
- **Errors** are given as codes. [One table](#error-and-warning-codes) has them all.
- **The label under a heading**, such as *Stable*, says how much a section can still change:
  [SPEC.md, 12](../SPEC.md#12-versioning). A5 has no rules and no label.
- The libraries do no network I/O.
- MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.

## Find an operation

| You want to know or do | Operations |
|---|---|
| Which accounts are here, and which one am I on | [`detect`](#detect), [`list`](#list), [`homes`](#homes), [`selectAccounts`](#accounts-to-look-in), [`accountAt`](#the-account-of-a-directory), [`accountOfFile`](#the-account-of-a-file), [`accountOfProcess`](#the-account-of-a-process), [`accountOfHook`](#the-account-of-a-hook), [`resolveReference`](#references) |
| Which account applies, and how to start it | [`resolve`](#a4-addressing), [`launchEnv`](#how-to-start-claude-code), [`applyEnv`](#applying-a-change), [`env`](#the-change-for-an-account), [`credentialLocations`](#credential-locations) |
| Who is signed in, and what is used | [`login`](#login), [`identity`](#identity), [`usage`](#usage), [`publishUsage`](#publishing-a-report), [`credentials`](#credentials), [`confirmLogin`](#a3-the-accounts-spec-file) |
| Limits and pools | [`available`](#operations), [`availableAt`](#operations), [`limits`](#operations), [`markLimited`](#operations), [`clearLimited`](#operations), [`limitFromUsage`](#where-entries-come-from), [`limitFromStatusLine`](#where-entries-come-from), [`pick`](#b6-pools-and-ordered-candidates), [`next`](#b6-pools-and-ordered-candidates), [`poolMembers`](#b6-pools-and-ordered-candidates), [`pickFrom`](#b6-pools-and-ordered-candidates), [`nextFrom`](#b6-pools-and-ordered-candidates) |
| Sessions | [`findSession`](#finding-a-session-to-go-on-with), [`organizationsOf`](#the-organizations-of-a-conversation), [`sessionsFor`](#sessions-of-a-project), [`sessionsForAll`](#listing-sessions), [`allSessions`](#listing-sessions), [`locateSession`](#locating-a-session), [`liveSessions`](#b3-live-sessions), [`sessionOfPid`](#the-session-of-a-process), [`handoverSession`](#b4-session-handover), [`planMove`](#planning-a-move), [`moveSession`](#moving-a-session), [`hopsOf`](#reading-the-records), [`ancestors`](#ancestors), [`parseSessionRef`](#a6-session-references), [`formatSessionRef`](#a6-session-references), [`projectSlug`](#project-slug) |
| Changing accounts | [`create`](#create), [`addAlias`](#aliases), [`renameAlias`](#aliases), [`removeAlias`](#aliases), [`specFile`](#reading-and-editing-the-spec-file), [`updateSpecFile`](#reading-and-editing-the-spec-file), [`claim`](#reading-and-editing-the-spec-file), [`unclaim`](#reading-and-editing-the-spec-file), [`slot`](#state-of-the-slot), [`adopt`](#adopt), [`activate`](#activate) |
| Paths and keys | [`canonicalPath`](#canonical-path), [`configDirKey`](#keys), [`osDirs`](#os-directories) |

## Contents

- [A1. Model](#a1-model): [Words used here](#words-used-here), [What each kind can do](#what-each-kind-can-do),
  [Setups of your own](#setups-of-your-own), [Names and logins](#names-and-logins), [The config home](#the-config-home),
  [What does not follow the config home](#what-does-not-follow-the-config-home)
- [A2. Storage](#a2-storage): [An account that only plain `claude` has used](#an-account-that-only-plain-claude-has-used),
  [Managed homes](#managed-homes), [Names](#names), [References](#references), [What cannot be listed](#what-cannot-be-listed),
  [Canonical path](#canonical-path), [Discovery](#discovery), [Which accounts are listed](#which-accounts-are-listed),
  [List](#list), [Homes](#homes), [Detect](#detect), [The account of a directory](#the-account-of-a-directory),
  [Gone, or not to be read now](#gone-or-not-to-be-read-now), [The account of a file](#the-account-of-a-file), [Keys](#keys), [Create](#create), [Aliases](#aliases),
  [Relocation](#relocation), [A name that follows `~/.claude`](#a-name-that-follows-claude)
- [A3. The account's spec file](#a3-the-accounts-spec-file):
  [Reading and editing the spec file](#reading-and-editing-the-spec-file), [File safety rules](#file-safety-rules)
- [A4. Addressing](#a4-addressing): [The names of variables on Windows](#the-names-of-variables-on-windows),
  [Step 0: normalise env](#step-0-normalise-env), [Step 1: env](#step-1-env),
  [Step 2: directory binding](#step-2-directory-binding), [Step 3: default](#step-3-default), [Result](#result),
  [Error and warning codes](#error-and-warning-codes)
- [A5. Why this and not the alternatives](#a5-why-this-and-not-the-alternatives)
- [A6. Session references](#a6-session-references)
- [B1. Env and paths](#b1-env-and-paths): [The change for an account](#the-change-for-an-account),
  [Credential locations](#credential-locations), [How to start Claude Code](#how-to-start-claude-code),
  [Applying a change](#applying-a-change), [Accounts as arguments](#accounts-as-arguments),
  [Accounts to look in](#accounts-to-look-in), [OS directories](#os-directories)
- [B2. Logins, identity and usage](#b2-logins-identity-and-usage): [Login](#login), [Identity](#identity), [Usage](#usage),
  [What a status line gives](#what-a-status-line-gives), [Credentials](#credentials)
- [B3. Live sessions](#b3-live-sessions): [Status](#status), [Before something is changed](#before-something-is-changed),
  [The session of a process](#the-session-of-a-process), [The account of a process](#the-account-of-a-process),
  [The account of a hook](#the-account-of-a-hook),
  [Limits of this](#limits-of-this)
- [B4. Session handover](#b4-session-handover): [The checks](#the-checks), [What cannot be looked at](#what-cannot-be-looked-at),
  [One folder under two names](#one-folder-under-two-names), [The copy](#the-copy), [The swap](#the-swap),
  [What `kept` says](#what-kept-says), [What somebody else writes meanwhile](#what-somebody-else-writes-meanwhile),
  [Fast-forward](#fast-forward), [Project slug](#project-slug), [Sessions of a project](#sessions-of-a-project),
  [Finding a session to go on with](#finding-a-session-to-go-on-with), [Locating a session](#locating-a-session),
  [Listing sessions](#listing-sessions)
- [B5. Availability state](#b5-availability-state): [The limits file](#the-limits-file), [Operations](#operations),
  [Where entries come from](#where-entries-come-from)
- [B6. Pools and ordered candidates](#b6-pools-and-ordered-candidates)
- [B7. Active slot (platform-gated)](#b7-active-slot-platform-gated): [State of the slot](#state-of-the-slot),
  [What `adopt` and `activate` share](#what-adopt-and-activate-share), [Adopt](#adopt), [Activate](#activate),
  [A slot that a kill has left halfway](#a-slot-that-a-kill-has-left-halfway),
  [While the slot is managed](#while-the-slot-is-managed)
- [B8. Hops between accounts](#b8-hops-between-accounts):
  [The organizations of a conversation](#the-organizations-of-a-conversation), [Planning a move](#planning-a-move),
  [Moving a session](#moving-a-session), [The hop record](#the-hop-record), [Reading the records](#reading-the-records),
  [Ancestors](#ancestors)
- [B9. Sharing between accounts](#b9-sharing-between-accounts)
- [Conformance suite](#conformance-suite)

## Names of files and variables

| Kind | Name |
|---|---|
| Account directory, or a link to one | `~/.claude-<name>` |
| Managed homes (A2) | `<OS data dir>/claude-code-multi-account/homes/h.<id>` |
| Variable that selects an account | `CLAUDE_CODE_MULTI_ACCOUNT` |
| Variable that says who set the selection | `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE` |
| Directory marker file | `.claude-code-multi-account` |
| Spec file inside an account | `.claude-code-multi-account.json` |
| Limits of an account without a login (B5) | `.claude-code-multi-account-state.json` inside the account |
| Slot lock (B7) | `~/.claude-slot.lock` |
| OS config and state directories (B1) | `<OS dir>/claude-code-multi-account` |

## A1. Model

*Stable*

The terms, the kinds of account and the rule for the global config are in [SPEC.md, 1](../SPEC.md#1-terms). This section adds what
the libraries need beyond that.

### Words used here

| Term | What it is | Changes |
|---|---|---|
| **Login** | Who is signed in: `{accountUuid, organizationUuid}`, Claude Code's own ids | Never |
| **Home** | One Claude Code config directory: sessions, settings and credentials | Its path is fixed. Who is signed in there can change. |
| **Name** or **alias** | A local label for a home | Any time, for a managed home (A2) |

Several homes can hold one login, and a home has one login at a time or none.

- A name means nothing on another machine.
- An **account** is a config directory as a tool addresses it. Most have a name. A managed home without one goes by its id, and a
  custom directory by its path.

An operation that returns a kind gives `default`, `plain`, `managed` or `custom`. For a link `~/.claude-<name>`, `plain` means
that it leads outside the homes directory. Directories such as `~/.claude-clientA` and `~/.claude-default` have an entry that
gives no name (A2) and are `custom`. See [Setups of your own](#setups-of-your-own).

### What each kind can do

The kind belongs to the account and not to the machine. One machine can have all of them, there is one contract for all, and most
tools never look at the kind:

| Capability | `managed` | `plain` | `default` | `custom` |
|---|---|---|---|---|
| Find | Yes | Yes | Yes | No, it has to be given ([Setups of your own](#setups-of-your-own)) |
| Find a session by its id (B4) | Yes | Yes | Yes | When `detect` lists it, with the account object, or as `lastOn` |
| Read sessions, launch | Yes | Yes | Yes | Yes, with the account object |
| Login, usage, limits (kept per login, B5) | Yes | Yes | Yes | Yes, with the account object |
| Claims, markers, pools (the spec file is made when first needed) | Yes | Yes | Yes | No: `INVALID_NAME`, and `MARKER_INVALID` for a path in a marker |
| Move a session to another account (B4, B8) | Yes | Yes | Yes | No, neither from it nor to it: `INVALID_NAME`, and `INVALID_SESSION_REF` for a path in a session reference |
| Be in the slot (B7, not on macOS), once the slot is managed | Yes | Yes | It is the slot, and `adopt` makes it managed | No: `INVALID_NAME` |
| Several names (`addAlias`, `removeAlias`) | Yes | `HOME_NOT_MANAGED`; links made by hand work | `HOME_NOT_MANAGED` | No: `INVALID_NAME` |
| Rename (`renameAlias`) | Yes, nothing moves | `HOME_NOT_MANAGED` (A2) | No | No: `INVALID_NAME` |
| An id that survives a rename | Yes | No, its path is its identity | Not needed | No, its path is its identity |

### Setups of your own

A `custom` directory works, but nothing can discover one that no entry in the home directory leads to. It is reached in one of
these ways:

- **The program was started on it**, with `CLAUDE_CONFIG_DIR`. It is then `current` and in `accounts` of `detect` (A2).
- **A tool has its path**, from its own settings for example. `accountAt(dir)` (A2) gives its account object, which works in every
  operation that takes one (B1).
- **The user makes a link `~/.claude-<name>` to it.** From then on it is a `plain` account with a name. Every tool finds it, and
  it can have claims and pools and have sessions moved. On macOS the login belongs to the text of the path (A2), so starting it
  through the link asks for one more sign-in.

There is deliberately no file that lists such directories (A5). The link is the declaration.

An operation that needs a name does not take a path.

- The spec file of a custom directory is not read, so claims and a pool in it do not count, and a reference by login (A2) does not
  find it.
- Directories such as `~/.claude-clientA`, whose name does not match the grammar, are `custom` too.
- Only `detect` finds those, and `locateSession`, `sessionsForAll` and `allSessions`, which look where it does.

`custom` is a kind of account, and `foreign` in the mapping of `CLAUDE_CONFIG_DIR` (A4) is the answer that no usable account has
that path.

- Every custom directory is `foreign` there.
- A `foreign` value is not always a custom directory: `detect` also knows accounts that cannot be looked into, and gives their
  name.

### Names and logins

- **Names locate.** Addressing, claims, pools, sessions and transcripts belong to a home. Any reference (A2) to that home finds
  them.
- **Logins identify.** Usage and limits belong to a login. "Is the same person signed in to both" is a comparison of logins (B2).
- "The same account" means the same directory (A2). "The same login" is written when that is meant.

### The config home

Claude Code computes its **config home** as

```
(CLAUDE_CONFIG_DIR ?? join(homedir(), ".claude")).normalize("NFC")
```

It takes the variable verbatim: no `~` expansion, no trimming, no trailing separator removal, no realpath.

- Using account X means running `claude` with `CLAUDE_CONFIG_DIR` set to X's config dir (A2), or unset for `default`.
- `claude` reads only `CLAUDE_CONFIG_DIR`. It never reads `CLAUDE_CODE_MULTI_ACCOUNT`, which exists for tools.

### What does not follow the config home

Most of what Claude Code keeps follows the config home: `.credentials.json`, `settings.json`, `projects/`, `sessions/`,
`file-history/`, `session-env/`, `tasks/`, `plans/`, plugins, skills.

The exceptions, which a conforming tool MUST know about, follow.

#### Global config file

The `.claude.json` that holds the login and per-project trust. [SPEC.md, 1](../SPEC.md#1-terms) says where it is for each account,
and the [table in SPEC.md, 2](../SPEC.md#what-is-at-claude) which one counts when `~/.claude` is a link or has another name.
Details:

- "Global" is Claude Code's word. It means not per project: every account has its own, and none is shared between accounts. It is
  not `settings.json`.
- The name is `.claude<suffix>.json`. The suffix is `-custom-oauth` when `CLAUDE_CODE_CUSTOM_OAUTH_URL` is set, else empty.
- Claude Code tests the legacy `.config.json` with `existsSync`, so a directory would count. This spec requires a regular file and
  accepts the difference.
- When `CLAUDE_CONFIG_DIR` is set, Claude Code uses `join(CLAUDE_CONFIG_DIR, ".claude<suffix>.json")`.
- The `globalConfig` field of a resolution (A4) reports the file that applies.

#### Credential store

On Linux the login is always `<config home>/.credentials.json`.

- On macOS it is a keychain item (A2), with `.credentials.json` as a fallback.
- On Windows it is `.credentials.json` unless Claude Code is using Windows Credential Manager
  (`CLAUDE_CODE_FORCE_WINDOWS_CREDMAN=1`, or the GrowthBook flag `tengu_windows_credman` cached in the global config).
- `CLAUDE_SECURESTORAGE_CONFIG_DIR` (undocumented, used for teammates) moves the credential store elsewhere and is inherited by
  child processes.
- When it is defined, even as the empty string, Claude Code uses it (an empty value means `~/.claude`), so every account then
  reads the default login.
- The `env` of the account's own `settings.json` can set it as well, and then no change to the environment takes it away.
- The spec does not use it, and reports it as an override.

#### Paths hard-coded to `~/.claude`

Claude Code uses these below `homedir()/.claude` regardless of `CLAUDE_CONFIG_DIR`: `.device-keys.json`,
`state/settings-review.json`, `state/unattended-serving-consent.json`, `state/served-calls`, `bridge-spawn/`.

- With `CLAUDE_CONFIG_DIR` set, IDE lockfile scanning also looks in `~/.claude/ide`.
- These are shared by every account.

#### An account that sends its sessions elsewhere

When the `env` object of the account's own `settings.json` sets `CLAUDE_CONFIG_DIR`, Claude Code keeps its sessions in that other
directory, and its global config where it was.

- This spec does not follow it.
- It is reported with the warning `CONFIG_DIR_REDIRECTED` (path: the settings file, `target`: the value as it is there), when the
  value is not empty and does not lead to the account's own config dir.
- A value that is no string counts as [Reading `settings.json`](#reading-settingsjson) says, and then there is no `target`.
- The credentials are read from that other directory too (seen on Linux, 2.1.356), so the login of such an account can be another
  than the one that is billed.
- `claude --resume` looks only in that other directory, so [`findSession`](#accounts-that-send-their-sessions-elsewhere) never answers with
  such an account.

#### What replaces the login

[SPEC.md, 1](../SPEC.md#1-terms) lists the variables and settings that replace the login entirely. Details:

- The six `CLAUDE_CODE_USE_*` are all that choose a provider in 2.1.356. `CLAUDE_CODE_USE_GATEWAY` is not among them: the login
  stays in use until there is a token as well, such as `ANTHROPIC_AUTH_TOKEN`, which is in the list.
- `ANTHROPIC_PROFILE` is a federation profile. It is read from `ANTHROPIC_CONFIG_DIR`, by default `$XDG_CONFIG_HOME/anthropic` or
  `~/.config/anthropic`.
- When one applies, the account's directory still holds history and settings but not the identity that is billed.
- A4 reports these as `overriddenBy`.
- Project settings (`.claude/settings.json` in the working tree) and managed settings can replace the login too, and are out of
  scope for `overriddenBy`.

## A2. Storage

*Stable. Provisional: `detect` and its account objects, and alias files on macOS*

Where accounts are, which ones are listed, managed accounts and references are in [SPEC.md, 2](../SPEC.md#2-where-accounts-are).
How an account is started is in [SPEC.md, 3](../SPEC.md#3-starting-claude-code-as-an-account).

| Account | Config dir | Global config file |
|---|---|---|
| `default` | `$HOME/.claude` | `$HOME/.claude.json` (Claude Code's asymmetry, not ours) |
| `<name>`, plain | `$HOME/.claude-<name>` | `$HOME/.claude-<name>/.claude.json` |
| `<name>`, an alias of a managed home | `<homes>/h.<id>` | `<homes>/h.<id>/.claude.json` |

### An account that only plain `claude` has used

When `~/.claude` is a link to `~/.claude-work`, plain `claude` writes `~/.claude.json` and no global config into `work`.

- So when `~/.claude` leads to the directory of a named account, that directory has no global config file of its own (none of the
  three names under [Which accounts are listed](#which-accounts-are-listed)), and the slot is not `managed` (B7), the global
  config file of that account is the one of `default`, and Claude Code is started on it as on `default`.
- Every operation that takes the account by name does both: `login` and the other readers, `env` (B1), and the `globalConfig` and
  `launchEnv` of `resolve` (A4).
- Started by its path it would be signed out.
- With `CLAUDE_CONFIG_DIR` set, `resolve` reports that value as given, and its `globalConfig` and `launchEnv` follow from the
  value (A4 Result).

### Managed homes

A managed home is `<data>/homes/h.<id>`, where `<data>` is the `data` directory of [`osDirs`](#os-directories).

- One link is read and no other file, so resolving a name does not depend on `XDG_DATA_HOME`.
- A link to such a link belongs to the same alias group ([Relocation](#relocation)). The group is managed when any member links
  straight to the home.
- When `~/.claude` links straight to a home that has no name, it is that home's only name.
- An alias file (macOS) that holds anything but a home id is listed as `unreadable`.
- Each alias link on macOS costs one more sign-in, and both logins must be of the same account. The logins differ, while both
  share one global config that says who is signed in. A tool SHOULD make the link there only when the user asks for it.
- On macOS a file and an entry `$HOME/.claude-<alias>` can name two different directories. That name has `state: "conflict"`, and
  using it is `ALIAS_CONFLICT`. No operation resolves that: the user removes the file or renames the directory.
- A file and a link with the same home id are one alias.

**A managed home is launched by its own path**, never through an alias, so that renaming one changes nothing for a login or for a
running `claude`.

- Its config dir and canonical path are that path.
- A managed home without any alias is not listed as an account, claims nothing and is in no pool, but its id is a reference to it,
  and `homes()` and `detect()` list it.

### Names

- The grammar matches the whole string, with no allowance for a trailing newline. It is lowercase only, so names behave the same
  on case-insensitive filesystems. A pool name has the same grammar.
- When `$HOME/.claude-<name>` is a link to a managed home, one `readlink` gives the path to launch with. A relative target is not
  taken for one, so such a name is a `plain` account.
- **Reserved names** are in `spec/reserved.json` with the reason for each, so every implementation reads the same data. `account`
  is reserved because `~/.claude-account` was the marker of the home directory before v0.3.0. `code-multi-account` is, because
  `~/.claude-code-multi-account` is that marker now (A4). `default` names `~/.claude`. The rest are known siblings left by other
  tools.
- A reserved name blocks **creation** only. A directory that already exists under a name reserved later is still discovered, with
  a `RESERVED_NAME` warning, and resolves with that warning too.
- **`default` is never a name taken from an entry in the home directory.** `~/.claude-default` is not `default` and has no name.
  - It is like a directory whose name does not match the grammar: `detect` has it as `custom` and `list` gives `NAME_NOT_USABLE`
    (both under [Which accounts are listed](#which-accounts-are-listed) and [Detect](#detect)), it claims nothing, is in no pool
    and cannot be named.
  - A macOS alias file named `default` is ignored.
  - `create`, `addAlias` and `renameAlias` refuse it as a new name with `RESERVED_NAME`, whatever the list of reserved names
    holds.
- **Case folding** where this spec compares paths case-insensitively is ASCII-only: `A-Z` map to `a-z`, every other character
  compares exactly. One input decides where: `caseInsensitive`, which says that the filesystem ignores case. The process wrapper
  sets it on every platform but `linux`, so also on macOS and Windows. Names are ASCII, so only the home part of a path can differ
  in non-ASCII case, which is not folded.

### References

Every operation that takes an account takes a reference. [SPEC.md, 2](../SPEC.md#2-where-accounts-are) has the forms: a name, a
home id, an account and organization, or an account alone.

- A UUID here is exactly 8-4-4-4-12 hex digits and is compared exactly.
  - A login whose ids look different has no such form.
  - No string fits two forms. One that fits none is `INVALID_NAME`.
- The last two forms look at every home, also those without a name, but not at one whose own `settings.json` replaces the login
  (A1).
  - They compare with the login in its global config (B2).
  - `selectAccounts` and `locateSession` compare with the login that the account object shows (B1), all others with that of the
    operation by name.
  - `logins: false` does not change this.
- Nothing found is `ACCOUNT_NOT_FOUND`: the path is the entry for a name, the home's directory for an id, and none for an account.
  An account id signed in to several organizations is `REFERENCE_AMBIGUOUS`.
- A home id means the home that its first alias leads to, and only without an alias the one in the homes directory. When all its
  aliases are dangling it is `ACCOUNT_UNAVAILABLE` (path: where they lead), and so is one without an alias whose entry in the
  homes directory is a link that leads nowhere (path: the entry).

An operation that needs one home fails with `REFERENCE_AMBIGUOUS` when an account has several. Nothing is picked silently.

These do not need one: `limits`, `available`, `availableAt`, `markLimited` and `clearLimited`, whose data belongs to the login;
`usage`, which uses the published report or the freshest cache among the homes; `selectAccounts`, which gives all of them; and a
session reference (A6), which means the home that holds the session.

`resolveReference(ref)` returns `{homes, login}`: for each home its name (the representative for an account or an id, the id
when it has no name), in the order of `homes()`, and the login of the first.

What a tool stores should survive a rename: the home id, or the name of a plain home, with the alias beside it for people. The
full account is right for something that should work on other machines too.

### What cannot be listed

Cannot be listed is not the same as not there. A directory that holds accounts can be there and not be listed ([When a directory
cannot be listed](#when-a-directory-cannot-be-listed)).

- No operation takes that for a directory with nothing in it where its answer depends on it.
- Three directories matter: the home directory, on macOS the directory with the alias files (together: the directories of the
  names), and the homes directory.
- `IO_ERROR` has the path of the first of them that cannot be listed, in that order.

What a reference gets, wherever one is followed:

| Reference | `IO_ERROR` |
|---|---|
| A name | When it is not found and a directory of the names cannot be listed. `default` is always found |
| A home id | When it is not found and any of the three cannot be listed |
| By login | When any of the three cannot be listed, also when a home was found, since another may be signed in |

What each operation answers:

| Operation | A directory of the names cannot be listed | Only the homes directory cannot be listed |
|---|---|---|
| `detect` | Warning `LISTING_FAILED`, `complete: false`. `IO_ERROR` when nothing is found | The same |
| `accountAt`, `accountOfFile` | No error. An account whose name cannot be seen is `custom` | No error |
| `list` | Warning `LISTING_FAILED` | Not listed by it |
| `homes` | `IO_ERROR` | `IO_ERROR` |
| `selectAccounts` without names | `IO_ERROR` | Not listed by it |
| `locateSession` without accounts, `sessionsForAll` | `IO_ERROR` | `IO_ERROR` |
| `allSessions` | No error. The directory is in `unread` (B4) | The same |
| `pick`, `next`, `poolMembers` | `IO_ERROR`: a list of members cannot say that one is missing | Not listed by them. `current` of `next` is a reference |
| `claim` | `IO_ERROR`: another account may claim the directory | The reference |
| `addAlias`, `renameAlias`, `removeAlias` | `IO_ERROR`: the result names every alias, and another may go through this one | The reference |
| `env`, `credentialLocations` | The reference. They do not require a name or id to exist, but one that is not found here is the error | The reference |
| `pickFrom` | A reference, when it reaches the candidate. It does not look past the first available one | The same |
| `nextFrom` | A reference, when `current` or any candidate is one | The same |
| `hopsOf`, `ancestors` | The reference. `ancestors` also when a session of the chain is in an account that is not found | The reference |
| Every other operation that is given a reference: `resolveReference`, `login`, `identity`, `usage`, `credentials`, `limits`, `available`, `availableAt`, `markLimited`, `clearLimited`, `liveSessions`, `sessionOfPid`, `sessionsFor`, the spec file operations, `unclaim`, `confirmLogin`, `activate`, `handoverSession`, `planMove`, `moveSession`, `selectAccounts` with names, `locateSession` with accounts | The reference | The reference |
| `resolve` | Goes on with what it finds: claims, the mapping of `CLAUDE_CONFIG_DIR` (an account it cannot see is `foreign`), and the count when `cwd` is gone or cannot be looked at. A reference it cannot follow is `IO_ERROR` | The reference |
| `mapConfigDir` | Goes on with what it finds | Goes on |
| `launchEnv` | `IO_ERROR` when claims have to be searched, a pool has to be read, `cwd` is gone or cannot be looked at, or a reference cannot be followed (B1) | The reference |
| `create`, `adopt` | Go on. They look at the entry of the new name itself | Go on |
| `slot` | Goes on. A managed home in the slot may be named by its id | Goes on |

Operations that list none of them are not in the table: those given an account object (B1), `configDirKey`, `canonicalPath`,
`applyEnv`, the OS directories and `publishUsage`.

A marker or a claim is followed like any reference, and `ENV_CONFLICT` is not said about two variables that cannot be compared. A
later entry of a marker list stays a warning (A4).

### Canonical path

The canonical config dir of a plain account `<name>` is exactly

```
path.join(home, ".claude-" + name).normalize("NFC")
```

with Node's `path.join` semantics for the platform (`path.posix` or `path.win32`), so duplicate and trailing separators are
collapsed and `.` and `..` are resolved lexically.

- `home` is the `home` input to the library (A4).
- When the caller does not supply it, it defaults to Node's `os.homedir()` rules: `$HOME` if set and non-empty, else the password
  database on POSIX; `%USERPROFILE%` on Windows.
- Drive-letter case is kept as given.
- `\\?\` prefixes are never produced.
- A relative path is never absolute and never matches an account.
- `canonical_path` is a pure function: it takes a name, never touches the filesystem and does not apply reservation.
- `canonical_path("default")` is `$HOME/.claude`, normalised to NFC as Claude Code computes its config home (A1). That is the
  config dir of `default` everywhere.
- For a managed home the canonical config dir is the normalised target of its link, or `<homes>/h.<id>`.

#### Unicode version

NFC is Unicode 16.0, the version the Go and TypeScript runtimes use.

- A runtime with an older table (for example Python before 3.14) normalises characters added in 16.0 differently, so an
  implementation MUST bundle its own Unicode 16.0 NFC tables and use them whatever the runtime provides.
- Checking the runtime version, or warning about it, does not make an implementation conformant.
- The conformance NFC cases only use characters stable since Unicode 6.0, so they pass on older runtimes and cannot detect the
  difference.
- That is a known limit of the suite.

#### Links and the macOS keychain

Symlinks are never resolved.

- On macOS Claude Code names the keychain item `Claude Code<oauth suffix>-credentials-<first 8 hex of sha256(config home)>` when
  `CLAUDE_CONFIG_DIR` is set, so `~/.claude-work/` and `~/.claude-work` are two different logins.
- The path of a plain home that is a link keeps its login when the data behind it moves.

**`default` is launched with `CLAUDE_CONFIG_DIR` unset, never set to `$HOME/.claude`.**

- Only the unset form uses the unsuffixed keychain item `Claude Code<oauth suffix>-credentials`, and only the unset form reads
  `$HOME/.claude.json`.
- `CLAUDE_CONFIG_DIR=$HOME/.claude` on any OS moves the global config to `~/.claude/.claude.json`, and on macOS it also selects a
  hashed keychain item, so it looks like a logged-out account.

### Discovery

Discovery lists the entries of `home` with `readdir` and considers those named `.claude-<name>` where `<name>` matches the grammar
**exactly, with exact case**, and is not `default`.

- `resolve()` and `list()` MUST both go through this readdir check, so that on a case-insensitive filesystem `.claude-Work` is not
  found as `work` by one and rejected by the other.
- Entries that do not match are no accounts, but see `NAME_NOT_USABLE` ([list](#list)) and [Detect](#detect).

Per entry, after `lstat` and `stat`:

| Entry | Result |
|---|---|
| Directory, or link to a directory, that can be looked into | `state: "ok"` |
| Link whose target is missing or cannot be resolved (unmounted drive, deleted target, loop, more than 40 hops) | It is **dangling**: `state` is `gone` or `unreadable` ([below](#gone-or-not-to-be-read-now)); addressing it is `ACCOUNT_UNAVAILABLE` |
| Regular file, or link to a non-directory | Not an account; warning `NOT_A_DIRECTORY`, except for `.claude-code-multi-account`, which is the marker file of the home directory (A4). A link of that name that leads nowhere is that file too, and so is an entry of that name that `lstat` or `stat` cannot look at: not an account |
| Cannot be looked into: `lstat` or `stat` of it fails in any other way, or `lstat` of `.claude-code-multi-account.json` in the directory fails with anything but `ENOENT` and `ENOTDIR` | `state: "unreadable"`; addressing it is `ACCOUNT_UNAVAILABLE` |

Aliases kept as files (macOS) are added to the entries, with the state of the home they name. When a file has the place of that home, the
entry is dangling, and its state is `gone`.

**Dangling** is a word of this document and no value of `state`. Every rule that speaks of a dangling entry is about a link, or an alias file, that
leads nowhere, whether it is reported as `gone` or as `unreadable`. An entry that is `gone` is still an entry: addressing it, by name, marker or
variable, is `ACCOUNT_UNAVAILABLE`, never `ACCOUNT_NOT_FOUND`, and never leads to another account.

Managed homes without a name have these states too.

`default` has a state by the same rules, from `~/.claude`.

- It is `ok` when nothing is there, and when a file is there (with the warning).
- Discovery always holds it, and it can always be addressed by name, whatever its state.
- Only `selectAccounts` and `locateSession` refuse it when they are asked for it by name and it is not `ok`: `ACCOUNT_UNAVAILABLE`
  (path: `~/.claude`).

The spec file of an entry that is not `ok` is not read, so such an entry stops neither claims nor pools.

### Which accounts are listed

[SPEC.md, 2](../SPEC.md#2-where-accounts-are) has the evidence rule for a plain directory and for `default`. Details:

- The evidence is a regular file (links followed) named `.claude.json`, `.claude-custom-oauth.json` or `.config.json`.
  - All three count, whatever the environment of the caller.
  - A link that cannot be followed counts too, since `.claude.json` may be a link ([Relocation](#relocation)).
  - Claude Code writes one of them into every directory it is started on with `CLAUDE_CONFIG_DIR`.
- Evidence is also any entry named `.claude-code-multi-account.json`, valid or not, since an invalid one has to be reported.
- No file is opened for this. A directory, FIFO or device with one of the first three names is no evidence.
- The rule is applied once for each directory, and not to each name.
  - A group ([Relocation](#relocation)) that contains `default` is listed as `default` is.
  - The rule does not change which name represents a group.
- An entry that is not `ok` is always listed, with its state. When `~/.claude` is a link that cannot be followed, that is such an
  entry.
- `settings.json` and `projects/` are not evidence: other tools use such names.
  - A copy of a plain account is listed, since nothing tells the two apart.
  - A copy of `~/.claude` is not, since its global config is outside it.

**The rule only decides what these operations return:** `list`, `homes`, `detect`, `selectAccounts` without names, and
`locateSession` without accounts, `sessionsForAll` and `allSessions`, which look in the accounts of `detect`.

- An account that is named explicitly is not checked, so `mkdir ~/.claude-work` and a first launch by name work with no setup.
- `resolve` still ends at `default`, whether that is listed or not.
- Pools, claims and references by login need no check, because the file they read is itself the evidence.

### List

`list()` returns `{accounts, conflicts, warnings}`: the accounts that are listed, `default` first when it is one of them, then
bytewise by name.

- A caller MUST NOT take `accounts[0]` for `default`.
- Each account is

```
{ name, home, configDir, state, hasSpecFile, hasGlobalConfig, aliasOf, specError, warnings }
```

- `home`: the id of a managed home, else null. `state` can also be `conflict` ([Managed homes](#managed-homes)).
- `hasSpecFile`: `.claude-code-multi-account.json` is a regular file (after following links).
- `hasGlobalConfig`: the effective global config file (A1) exists as a regular file. Both `has*` are false when `state` is not
  `ok`.
- `aliasOf`: the alias representative's name, or null ([Relocation](#relocation)).
- `specError`: null, or `{code: "SPEC_FILE_INVALID", path}` (A3). The account is otherwise listed normally.
- `warnings`: account-level, `RESERVED_NAME` for a reserved name that exists (never for `default`), and `CONFIG_DIR_REDIRECTED`
  (A1) for an `ok` account.
- Top-level `warnings` holds `NOT_A_DIRECTORY` and `NAME_NOT_USABLE` entries `{code, path}`. `NAME_NOT_USABLE` is for a directory
  `~/.claude-*` that has evidence and whose name does not match the grammar, such as `~/.claude-work.bak` or `~/.claude-clientA`,
  and for `~/.claude-default`. It is left out when that is the directory of an account or managed home that has a name or id.
- `conflicts`: claim conflicts (A4 step 2). Each is `{path, accounts}`, sorted by `path`.
- When the home directory is there but cannot be listed, `list` gives what can be found without, which is `default`, and the
  warning `LISTING_FAILED` (path: the directory). On macOS the same holds for the directory with the alias files.

### Homes

`homes()` returns every home once, as `{id, kind, name, configDir, aliases, login, expectedLogin, state}`.

- `kind` is `managed`, `plain` or `default`.
- `name` is a reference to it.
- `aliases` are all its names, sorted bytewise, with `default` among them when `~/.claude` leads to it.
- `login` is as in B2.
- `expectedLogin` is the recorded one (A3), also `null` when the spec file is invalid.
- The order is that of `list()`, then managed homes without a name by id, also when they cannot be used.
- `state` is by the same rules as in `list`. For a home without a name, its entry in the homes directory is what is looked at.
- A file in the homes directory that no name leads to, or a link to one, is no home and is ignored.
- An alias whose home is gone is listed by itself.
- The result is a plain list and cannot say that something is missing, so `homes` is `IO_ERROR` (path: the directory) when a
  directory that `detect` lists ([Detect](#detect)) cannot be listed.

**A directory is given once**, also among the managed homes without a name: two entries are one directory when both lead, after
following links, to the same device and inode.

- A home without a name is left out when its directory is that of a listed account (state `ok` or `unreadable`) or of a home with
  a bytewise smaller id.
- This holds wherever those homes are looked at: `homes`, `detect` and references by login.
- A home that is a link is allowed, so a home can be moved.

### Detect

`detect({logins})` answers which accounts a program has to deal with, on any machine: one account in the usual place, or several.

It returns `{accounts, current, default, unavailable, complete, warnings}`.

#### `accounts`

**`accounts`** are the directories that are listed and can be read, each once. An account without a name is `custom`. They are:

1. those of `selectAccounts` (B1), in its order;
2. managed homes without a name, by id, each directory once ([Homes](#homes)). They are left when somebody deletes the link.
   `name` is the id. Those that cannot be looked into are in `unavailable`;
3. `~/.claude-default`, and directories `~/.claude-<x>` where `<x>` does not match the name grammar but does once its upper case
   letters are folded, such as `~/.claude-clientA`: those with evidence, all sorted bytewise together. They are `custom`: they
   claim nothing and are in no pool;
4. the directory of `current`, when it is not one of these. It needs no evidence. When it is that of an account with a name, the
   entry is what `selectAccounts` gives for that name.

Two directories are the same when their `key` is equal or their device and inode are.

Each account is

```
{ name, label, home, kind, aliases, configDir, projectsDir, globalConfig, login, launchEnv, overriddenBy, key }
```

- `name`: a reference to it, `null` for `custom`. `home`: the id of a managed home, else `null`. `kind`: A1.
- `aliases`: all its names, sorted bytewise, with `default` among them when `~/.claude` leads to it. `[]` for `custom` and for a
  managed home without a name.
- `label`: what to show to a person ([`label`](#label)). It is not a reference.
- `projectsDir`: where its transcripts are, which is `configDirKey` of `projects` in `configDir`. It is always there, also when
  nothing is at that place. Links are followed, so two accounts can have the same one. A path that a program finds below it goes
  to `accountOfFile`.
- `globalConfig`: A1. `login`: as in B2, from that file.
- `launchEnv`: the `{set, unset}` that starts Claude Code on it (B1). `configDir` MUST NOT be exported in its place.
- `overriddenBy`: what still replaces the login once `launchEnv` is applied to the environment of this process, such as an API
  key. It is what `launchEnv()` (B1) returns under that name, for this `configDir`: from the environment and from the
  `settings.json` in it, in the same order. `CLAUDE_SECURESTORAGE_CONFIG_DIR` is in it only when the settings have it, since
  `launchEnv` unsets the other. `[]` means that nothing does. `null` means that it was not read, which is so with `logins: false`
  and only then.
- `key`: what to group data about it under ([Keys](#keys)). To start it again later, store `configDir`.

#### `label`

The label is the `name`, which for a managed home without another one is its id.

- An account without a name has its `configDir`, normalised lexically and with no link followed.
- When that is the home directory it is `~`, and when it is below it, `~`, the separator of the platform and the rest:
  `~/.claude-clientA`, `~\.claude-clientA`.
- The home directory is compared as text, without case on a case-insensitive filesystem.
- So no two entries have the same label, a label does not change when another account appears, and a path cannot be taken for a
  name.
- `current` and `default` have the label of their entry in `accounts` or `unavailable`, also when `CLAUDE_CONFIG_DIR` spells the
  directory another way.

#### `launchEnv`, `globalConfig` and `login`

These three always describe the same thing:

| The account | `globalConfig` and `login` | `launchEnv` |
|---|---|---|
| `plain`, or `managed` | Its own | That of `env(name)` (B1) |
| Named `default`, unless the slot is `managed`. This row wins over `managed`: `~/.claude` can link by hand to a home with a global config of its own | Those of `default` | That of `env("default")` |
| `~/.claude` leads to it and it has no global config of its own ([see above](#an-account-that-only-plain-claude-has-used)) | Those of `default` | That of `env("default")`. The name stays |
| In a `managed` slot (B7) | Its own | By its own path. A managed home without another name has the name `default`, and its `configDir` is its own path |
| `custom` | Its own | Set `CLAUDE_CONFIG_DIR` to it, unset `CLAUDE_CODE_MULTI_ACCOUNT`, which would disagree, and what `env` always unsets |

#### `current`

It is the account this process runs on by Claude Code's own rule.

Only `CLAUDE_CONFIG_DIR` is looked at (empty is unset), so a stale `CLAUDE_CODE_MULTI_ACCOUNT` cannot make `detect` fail.

- **Unset:** what plain `claude` uses.
  - It is `null` when `default` is not used: neither is `~/.claude` a directory nor is there evidence for it in `$HOME`.
  - In a `managed` slot it is that account.
  - Otherwise it is the entry that `~/.claude` leads to, with `configDir` `~/.claude` and `default`'s `globalConfig`, `login` and
    `launchEnv`.
- **Set:** `null` when it is relative or names no directory, with the warning `CONFIG_DIR_MISSING` (path: the value as given).
  - Otherwise `configDir` is the value as given, `globalConfig` follows from it (A1), and `launchEnv` sets it again.
  - Name, home and kind are what the mapping of A4 gives, with the representative's name in place of `default` when `~/.claude`
    leads to a named account.
  - `CLAUDE_CODE_MULTI_ACCOUNT` is set to that name, and unset for a managed home or a custom directory.
  - When the mapping says `foreign` and another entry has the same `key`, `current` has the name, home, kind and aliases of that
    entry, also of one in `unavailable`.
  - Of several there, a named account goes before `default`, and `default` before one without a name.
  - `CLAUDE_CODE_MULTI_ACCOUNT` stays unset for one in `unavailable`.
  - An account that the mapping names, and that is in `accounts` or `unavailable` under another spelling of its directory (A1), is
    not added a second time: `current` has the `key` of that entry.
  - So has a value whose NFC form is the directory of an account with a name in `unavailable`, which the mapping cannot name.

How `current` finds its entry when the variable is set: after the mapping, the first entry of `accounts` with the same `key` or
device and inode is its entry, and `current` takes its `key`.

- Only when there is none, `unavailable` is searched by `key`.
- Name, home, kind and aliases are taken from the entry only when the mapping says `foreign`.
- When neither list has it, it is added: to `unavailable` when it cannot be looked into, else to `accounts`.

An entry `~/.claude` that is `unreadable` counts as used.

`current` is then described as usual, and the directory is in `unavailable`.

The fields of `current` can therefore differ from the entry with the same `key`.

- There is one exception.
- When `CLAUDE_CONFIG_DIR` names a directory and means `~/.claude`, and the slot is not `managed`, that entry has the
  `globalConfig`, `login` and `launchEnv` of `current`.
- This holds for every operation that returns an account object.
- Otherwise a machine with one account and `CLAUDE_CONFIG_DIR=$HOME/.claude`, as in Anthropic's development container, would look
  signed out.

#### `default`

It is what `current` would be without `CLAUDE_CONFIG_DIR`, `null` by the same rule.

- When `CLAUDE_CONFIG_DIR` names a directory and means `~/.claude`, and the slot is not `managed`, it is `current`.
- It is what plain `claude` uses, for a program that itself runs on another account.
- The entry of `accounts` with the same `key` is not always the same login: when `~/.claude` is linked by hand to an account with
  a global config of its own, that entry has the login in it, and plain `claude` the one in `~/.claude.json`.

#### `unavailable`

It has what cannot be looked into, as `{name, label, home, kind, configDir, state, key}`: the entries that are not `ok`, in the
order of `list()`; managed homes without a name; directories like `~/.claude-clientA`; and the directory in `CLAUDE_CONFIG_DIR`,
which is then `current` but not in `accounts`.

- `state` is `gone` or `unreadable`, as [below](#gone-or-not-to-be-read-now), or `conflict` ([Managed homes](#managed-homes)).
- `gone` is mostly a link to a deleted directory. A program passes over it for a start or a search, and keeps what it has recorded about it. It can tell the user that the link is left.

`unavailable` is about entries, so a directory can be in it and in `accounts`.

An example: `~/.claude` is missing, `~/.claude.json` is there, and `~/.claude-clientA` is a link to `~/.claude`. `default` is in
`accounts`, and the link, which leads nowhere, is in `unavailable` with the same `key`.

#### When a directory cannot be listed

`detect` lists the home directory, the homes directory and, on macOS, the directory with the alias files.

- One of them that is there but cannot be listed gives the warning `LISTING_FAILED` (path: the directory), and `detect` returns
  what it finds without: `default`, `current`, and what the others hold.
- A file in place of one of the last two is the same as no directory.
- Managed homes whose names cannot be found go by their id.

This is so wherever this reference says that a directory cannot be listed:

- A directory that is missing is not there, and that is no failure. But when some part of its path is a link that leads nowhere,
  such as an OS data directory on a drive that is not mounted, it cannot be told whether it is there: that is a failure to list
  it. An implementation looks for such a link only after listing has said that there is no directory (`ENOENT` or `ENOTDIR`).
- On macOS the directory with the alias files also counts as one that cannot be listed when it has entries and cannot be searched,
  so that no file in it can be reached.

#### `complete`

It is `true` only when all of them could be listed, `unavailable` is empty and there is no `CONFIG_DIR_MISSING` warning.

`complete` says nothing about custom directories elsewhere, since only the one that this process runs on is known.

#### `warnings` and errors

`warnings` holds `LISTING_FAILED`, `CONFIG_DIR_MISSING`, `NOT_A_DIRECTORY`, `CONFIG_DIR_REDIRECTED`, and `NAME_NOT_USABLE` for the
directories that `list()` gives it for and that are not the same directory as one in `accounts`, `current`'s included, whatever
the path to it.

Errors, when nothing was found, which is when `accounts` and `unavailable` are both empty:

- `CLAUDE_NOT_FOUND` (path: `~/.claude`) when everything could be listed. The message says that Claude Code has not been used
  here, which is not the same as not installed. When `CLAUDE_CONFIG_DIR` is set, the message names its value.
- `IO_ERROR` (path: the directory) when one could not be, the home directory first. For this error, `~/.claude` and the directory
  in `CLAUDE_CONFIG_DIR` do not count as found when `lstat` of them fails, since they may not be there.

A working directory that is gone (A4) does not matter.

With `logins: false`, `login` and `overriddenBy` are `null` everywhere, and no login or settings of an account are read, so
`CONFIG_DIR_REDIRECTED` is not given.

That is for programs that run on every repaint.

#### How to use the result

**Deleting what a tool has stored.** A record may be deleted when the directory it came from has just been read and the record is
not in it.

- An account that is not in `accounts` is no reason to delete: the empty mount point of a drive that is not mounted cannot be told
  from a directory that has not been used.
- For data that cannot be tied to a directory that was read, such as rows under an old path, `complete` must be `true` as well.

**Reading it again and again.** One result is about one moment.

- A program reads it once and then decides, and does not wait in between: the user can switch the slot meanwhile.
- One that looks often uses `logins: false`, and reads the logins when it shows them.

**Remembering a choice.** Store the `configDir` of an entry of `accounts`, and start with the `launchEnv` that
`accountAt(configDir)` gives then.

- Do not store the `key` for this. It is the real path, and on macOS the login belongs to the path as it is written, so a custom
  directory behind a link would be another login.
- Do not store a `launchEnv`: which one is right can change.
- For "whatever plain `claude` uses", store that choice and not a path, and take `default` when it is needed.

There is no field for the kind of machine. One account in the list, or several, is the whole difference.

### The account of a directory

`accountAt(dir, {logins})` returns the account object of any directory, for a tool that stored a path earlier or has one in its
own settings.

- The directory may be missing, or not be an account at all.
- The rows are tried in this order, against `detect` in the same environment, so the directory of `current` is among the entries.
- Within the first row the first entry in the order of `accounts` wins.

| The directory | The account |
|---|---|
| It is that of an entry in `accounts` of `detect`, by `key` or device and inode | That entry, with the `configDir` it has there |
| The mapping of A4 gives an account for the path. This is one that is not listed, such as `~/.claude` or `~/.claude-work` before they are used | As `detect` would describe it, by its representative |
| It has the `key` of an entry in `unavailable` that is not `default` and does not follow `~/.claude` (a named one first, one that is `conflict` last) | Name, home, kind, `configDir` and aliases of that entry. `launchEnv` sets `CLAUDE_CONFIG_DIR` to that `configDir` and unsets `CLAUDE_CODE_MULTI_ACCOUNT` |
| It has the `key` of `~/.claude` (compared case-insensitively on such a filesystem) | `default` |
| Any other, also one that is missing | `custom`: `configDir` is the path as given, and `launchEnv` sets `CLAUDE_CONFIG_DIR` to it |

- The object has one more field, `state`.
  - It is about the directory: `ok`, `gone` or `unreadable`, as [below](#gone-or-not-to-be-read-now).
  - `gone` is normal for `default` and for a new account.
  - For `custom` it means that Claude Code would start signed out in a new directory.
  - Only `accountOfFile` gives it too: in `accounts` of `detect` it would say `ok`, except for a `default` that has only its
    global config.
- `launchEnv` therefore never sets `CLAUDE_CONFIG_DIR` to `~/.claude`, unless this process itself has it set to that.
- `accountAt` of `~/.claude` gives the account that is active.
  - Its login is not always the one plain `claude` uses.
  - That is `default` of `detect`.
- A path that a link `~/.claude-<name>` leads to is that plain account, so `launchEnv` starts it through the link. On macOS the
  login belongs to the text of the path (A2), so that is another keychain item than the one of the path that was given.
- A path that is not absolute is `INVALID_ENTRY`.
  - There is no other error of its own.
  - When the home directory cannot be listed, a named account can come out as `custom`, which starts the same directory.
- With `logins: false`, `login` and `overriddenBy` are `null` and not read.

### Gone, or not to be read now

A deleted account can be passed over. One on a drive that is not mounted should stop the program, or it goes on with another
login. `state` tells the two apart, by one rule wherever there is one: in `list`, `homes`, `unavailable` of `detect`, `accountAt`, `accountOfFile`
and the warning `ACCOUNT_UNAVAILABLE` of `launchEnv`. The first row that matches decides:

| The directory | `state` |
|---|---|
| It is a directory and can be looked into ([Discovery](#discovery)) | `ok` |
| It is a directory and cannot be looked into, or looking at it fails with anything but `ENOENT` and `ENOTDIR`. A loop of links is such a failure | `unreadable` |
| It is a file or anything else that is no directory, or a link to one | `gone` |
| Nothing is there, and a link on the way that leads nowhere itself has `..` after a name in its target, such as `/data/x/../old` | `unreadable` |
| Nothing is there, and the directory that would hold it is one for drives (below) | `unreadable` |
| Nothing is there, and the directory that would hold it can be listed | `gone` |
| Any other: that directory is missing, closed, or no directory, or there is none, as for a drive of Windows | `unreadable` |

- "The directory that would hold it" is the parent of the [key](#keys). So links are followed as far as they lead, and for a link
  that leads nowhere it is the one that held its target, not the one with the link.
- **`gone` means that nothing is there now**, and not that it never comes back. Pass over it for a start or a search, and keep what was recorded about
  it.
- `list` and `homes` say `ok` for `default` when nothing is there, or a file: it can be used all the same.
- Where a target with `..` after a name leads depends on that name, which can be a link on a drive that is away. In the path that was given, `..` is
  only text, as everywhere.
  - The [key](#keys) of such a directory is a guess, and can be that of another account. So `accountAt`, and all that looks for the account of a
    directory, does not take it for that one: it is the account whose own path it is, or one without a name, and `unreadable`.
- `gone` is only said when it was seen that nothing is there. Everything else is `unreadable`, since a wrong `gone` makes a program
  go on with another account.
- **The directories for drives** are `/Volumes`, `/mnt`, `/media`, each directory right in `/media`, and each right in `/run/media`, on
  every system but Windows. Drives are mounted right in them, and many systems remove the mount point when a drive is unmounted.
  - Each of them can be a link: some systems have `/mnt` as a link to `/var/mnt`, and `/media` as one to `/run/media`. So their
    [keys](#keys) are compared with the parent of the key, without regard to case where the file system has none. "Right in" goes by the key of
    `/media` and `/run/media` too, and an entry there that is a link counts with its own key. One of these two that cannot be listed shows no such
    links.
  - It does not matter by which path the directory was given, or whether a link led to it. What one of them leads to is a directory for drives,
    whatever else is in it.
  - The cost: a directory that was really deleted right there, such as `/mnt/old`, stays `unreadable`. A program then stops for it until
    the user removes the link or the stored path.
  - One further down, such as `/media/p/DISK/claude`, is `gone` when `DISK` is there, and `unreadable` when it is not.
- **A mount point that stays**, such as one in `/etc/fstab`, is an empty directory while its drive is away. An account below it looks
  deleted, so it is `gone`. One that is the mount point itself is `ok`, and nobody is signed in there. The same goes for a drive that is
  mounted elsewhere and takes its mount point with it: that is `gone`. A program that has recorded who was signed in can see the first
  two: when it finds nobody, or somebody else, it asks the user and does not go on.

| Example | `state` |
|---|---|
| `~/.claude-old`, and nothing is there | `gone` |
| `~/.claude-old` is a link to `/data/old`, which was deleted, and `/data` can be listed | `gone` |
| `~/.claude-work` is a link to `/mnt/usb/claude/work`, and `/mnt/usb/claude` is not there | `unreadable` |
| `~/.claude-work` is a link to `/run/media/p/DISK`, and `/run/media/p` can be listed and does not have it | `unreadable` |
| `~/.claude-work` has mode 0000 | `unreadable` |

### The account of a file

`accountOfFile(path, {logins, detected})` returns the account that a transcript belongs to, or any other file in a config
directory, for a tool that has paths, such as search results.

- The file need not exist.
- It returns the account object that `accountAt` gives for the directory it finds, with `state`, or `null`.
- It is not `accountAt`, which takes any path for a config directory: a transcript given to `accountAt` comes back as a `custom`
  account.

`detected` is an earlier result of `detect` in the same environment.

- The answer is then about that moment, and `detect` does not run again for every path.
- `login` and `overriddenBy` are read now, whatever `detected` was made with.
- A path that is not absolute is `INVALID_ENTRY`, and there is no other error of its own.

There are three candidates.

The path is normalised lexically first, and split at both separators on Windows.

- **Inside.**
  - Go from the path itself up through its parents.
  - The first one whose `key` is that of an entry in `accounts` or `unavailable`.
  - Only when there is none, the same with the real path of the file, which is `configDirKey(path)`.
- **By form.** `<dir>`, when the path as written is `<dir>/projects/<slug>/<id>.jsonl`, or is below
  `<dir>/projects/<slug>/<id>/subagents/` and ends in `.jsonl`.
  - `<slug>` begins with `-`, or with a letter and `--` as on Windows, and `<id>` fits the session id grammar (B4).
  - When several `projects` fit, it is the last one.
  - `projects` and `subagents` are compared exactly.
- **Shared.** The account whose `projectsDir` the path is below.
  - It is looked for with the real path, and then with the path as written: a project folder in a shared `projects` can be a link
    itself, and then the real path is elsewhere.
  - Of nested ones the deepest.
  - Of several accounts with that `projectsDir`, the one of `current` when it is among them, else the first in the order of
    `accounts`.

The first row that matches decides:

| | The account |
|---|---|
| Inside was found, and by form does not give a directory below it. When inside was found with the real path, the form of the real path is taken here | Inside |
| Shared was found with the real path, and the form of the real path does not give a directory below the parent of that `projectsDir` | Shared |
| Shared was found with the path as written, and by form does not give a directory below the parent of that `projectsDir` | Shared |
| By form was found | By form |
| Else | `null` |

| Path | Account |
|---|---|
| `~/.claude/projects/-p/a.jsonl`, where `~/.claude` is a link to `~/.claude-work` | `work`: where it leads now |
| `~/.claude-work/projects/-p`, `~/.claude-clientA/history.jsonl` | That account. Any file or folder in it will do |
| `~/.claude-p1/projects/-p/s.jsonl`, where `projects` is a link and `p2` has the same | `p1`: the path says so |
| The same file by its real path | `p2` when this process runs on it, else `p1`. Both can resume it |
| `~/else/projects/-p/e.jsonl`, a directory that is not listed | `custom` |
| `~/projects/-foo/.claude-old/projects/-p/gone.jsonl` | That of `~/projects/-foo/.claude-old`, also when the home directory is itself an account |
| `~/else/projects/-p`, a directory that is not listed | `null`: it could be any folder |

After the slot has moved, an old path `~/.claude/projects/...` gives the account that is there now and not the one that the file
was in.

- Nothing on disk tells the difference.
- **A tool stores paths below `projectsDir`, not below `~/.claude`.**

### Keys

The `key` of a config directory is its real path, with links and junctions followed and, on a case-insensitive filesystem, spelled
as stored.

- `configDirKey(dir)` gives it for any absolute path, such as one from a tool's own settings.
- Another path is `INVALID_ENTRY`.
- It never fails for a directory that is not there.
- The path is first normalised lexically. When its real path cannot be found:
- If it is a link and the failure is `ENOENT` or `ENOTDIR`, the key is that of its target, a relative one taken from the real path
  of the parent, for at most 40 links. So an account keeps its key while its drive is not mounted.
- In every other case, a loop or a permission error included, it is the key of the parent plus the last component.

A key survives a switch of the slot, and a rename of a managed home.

It changes when a plain or default account becomes managed and when the directory moves, and a tool that stores data has to expect
that.

### Create

`create(name)` makes a managed home with mode 0700, writes a minimal `.claude-code-multi-account.json` containing exactly
`{"version": 1, "createdAt": "<now>"}` (A3), and then makes `name` its first alias: a file on macOS, a link elsewhere.

- It returns `{name, home, configDir}`.
- It fails with `INVALID_NAME`, `RESERVED_NAME` or `ACCOUNT_EXISTS`, in that order.
- Any existing entry at the path blocks it, including a dangling link, and on a case-insensitive filesystem a differently cased
  entry.
- On macOS an alias file blocks it too.
- Logging in is left to `claude` itself.

### Aliases

| Operation | Effect |
|---|---|
| `addAlias(ref, alias, {link})` | Another name for the home |
| `renameAlias(alias, to)` | Makes the new name, then removes the old, so an interruption leaves both and never none |
| `removeAlias(alias, {link})` | Removes the name, never the home |

- All return `{home, aliases}`, the id and its names afterwards. They run under the lock `aliases.lock` beside the homes
  directory (A3 lock rules).
- For a home that is not managed they fail with `HOME_NOT_MANAGED`: its name is its directory. `renameAlias` and `removeAlias`
  take the alias itself, never `default`.
- They check the reference or alias first, then that the home is managed, then the new name.
  - The rest is only checked under the lock, after these have been checked again there (A3).
  - So of two `removeAlias` for the last two names, one is `LAST_ALIAS`.
  - The lock is beside the homes directory that holds the home, and is left out when that directory is gone.
  - `create` and `adopt` need no lock for the name, since making a link or file fails when it is taken.
  - That is `ACCOUNT_EXISTS` in all four, also when somebody took the name after it was looked for.
- A new name is checked as in `create`: `INVALID_NAME`, `RESERVED_NAME`, `ACCOUNT_EXISTS`.
- Removing the last name of a home that exists is `LAST_ALIAS`. A name whose home is gone can be removed.
- An alias that `~/.claude` goes through (B7) cannot be renamed or removed: `SLOT_STATE`. Activate the account again first, which
  links it straight to the home.
- An alias that the link of another alias goes through cannot be renamed or removed either: `ALIAS_IN_USE`. Rename or remove the
  other one first. A rename makes its link go straight to the home.
- Only links and alias files are removed. A real directory is never touched.
- `link` matters on macOS only. `addAlias` with it also makes the link, for a new alias or for one the home has. `removeAlias`
  with it removes only the link. A link moves along when its alias is renamed, which is a new login for whoever uses it.
- The caller makes sure that nothing runs with the old link as `CLAUDE_CONFIG_DIR`: Claude Code would create a directory there on
  its next write. Tools that launch by the home's path are not affected.

#### Making a plain home managed

A plain home becomes managed when its directory is moved to `<homes>/h.<id>` and an alias takes its place, with every Claude Code
process of the user stopped.

- That is a tool's job, since it also has to rewrite paths in settings.
- On Linux the directory and a prepared link can be swapped in one `renameat2(RENAME_EXCHANGE)`.
- On macOS the path changes, so the user signs in again.

#### Renaming a plain account

An implementation MAY reject it, or rename the directory as it is, and MUST document which.

- The libraries reject it with `HOME_NOT_MANAGED`.
- One that accepts it has to deal with this:
- Everything that stored the name or the path sees a new account: markers, session references, hop records, shell aliases, keys.
- Plugins and hooks in the account hold absolute paths.
- Other links to the directory dangle, the slot included.
- macOS asks for a new sign-in.

A managed home can be renamed without any of this. Making the account managed first is therefore the way to a rename without these
effects, and is never required.

### Relocation

An account dir MAY be a symlink (a directory junction on Windows) to wherever the data actually lives.

- Tools address it by the link path and never the target, except for a managed home ([Managed homes](#managed-homes)).
- A junction is a reparse point with tag `IO_REPARSE_TAG_MOUNT_POINT`; other reparse points (such as OneDrive placeholders) are
  not junctions.
- **Link the directory, never files inside it.** Claude Code opens `.credentials.json` with `O_NOFOLLOW` and treats a link there
  as unreadable. A link on a parent directory is fine.
- **`.claude.json` MAY be a link, one hop only.** Claude Code writes it through a symlink by reading the link once and replacing
  the target atomically; a chain of links would have its middle link replaced by a regular file.

**Alias groups.** Two account paths that resolve to the same directory (same device and inode) are one account under several
names.

- An alias group is the set of `ok` accounts with one identity.
- Its **representative** is the first named account in name order that does not follow `~/.claude`
  ([below](#a-name-that-follows-claude)), else `default`.
- Every member other than the representative, `default` included, carries `aliasOf: <representative>`; the representative has
  `aliasOf: null`.
- Claims, claim conflicts, pool membership (B6) and the `resolved-target` mapping row (A4) all use the representative, so an
  account's own claims bind to its stable name and not to `default`, which moves when the slot is switched (B7).
- A path whose identity cannot be determined is never equal to another path, so it never forms an alias.
- **A link that you re-point between accounts yourself** is a name whose account changes.

### A name that follows `~/.claude`

Some tools and people keep a link such as `~/.claude-current` to `~/.claude`.

- When `~/.claude` is itself a link or is not there, an entry `~/.claude-<name>` follows it when it is a link and following it,
  one link at a time, arrives at the entry `~/.claude`.
- That entry is recognised by `lstat` (device and inode of the link itself), or by being named `.claude` in the home directory
  (the same directory by device and inode).
- The second holds also while the slot is switched.
- On a case-insensitive filesystem `.Claude` is that name too (case folding as above).
- Such a name means whatever `~/.claude` leads to now.
- It moves at every switch, so nothing is decided by it: every operation answers as if the entry were not there, with these
  exceptions.
- It is in `aliases` wherever `default` is. `list` gives it with the `home`, `configDir`, `hasSpecFile` and `hasGlobalConfig` of
  the representative and `aliasOf` its name, which is `default` when there is no other.
- As a reference it means the representative of the group of `default`, and results and records have that name. `env` and
  `credentialLocations` do the same when `~/.claude` cannot be looked into, which gives those of `default`.
- When it is not `ok`, it is listed with its state like any entry (`list`, `homes`, `unavailable`), but never describes a
  directory that has another name, `default` included. A reference to it is then `ACCOUNT_UNAVAILABLE`.
- `renameAlias` and `removeAlias` refuse it with `HOME_NOT_MANAGED`, like `default` and whatever its state.
- Its name is taken for `create`, `adopt`, `addAlias` and `renameAlias`.

Details:

- When `~/.claude` is a directory, no name follows it.
- When `~/.claude` is not there, only its name can be recognised, and a name that follows it is dangling and in no `aliases`.
  This is also what an operation can see in the middle of a switch on Windows, where the link is removed and made again (B7).
- One link is followed like this: a relative target starts at the real path of the directory that holds the link. Separators and
  `.` at the end of the target are dropped. Its last component is then looked up with `lstat` in the real path of the rest. A
  target that ends in `..`, a part that cannot be resolved, and more than 40 links do not arrive.
- A link to a directory below `~/.claude`, such as `~/.claude/sub`, does not follow it. It is another directory and stays `plain`.
- An alias file (macOS) follows nothing, since it holds an id. A name that has one and such a link is `conflict`, as with any
  other link.
- A managed home whose only name follows `~/.claude` has the name `default` while it is there.
- When `~/.claude` is a loop, nothing can be started on it, and `accountAt` of any other link into the loop is a `custom`
  directory that is `unreadable`.
- The names in the result of `addAlias`, `renameAlias` and `removeAlias` are those of the home, without these and without
  `default`.
- A hop record (B8) that has such a name from before this rule is left as it is, and no longer matches a session.

## A3. The account's spec file

*Stable*

[SPEC.md, 7](../SPEC.md#7-the-formats) has the file, its keys, and what makes it invalid. [SPEC.md,
6](../SPEC.md#6-reading-shared-files) has the rules for every JSON file. This section adds the errors and the operations.
`default` MAY have a spec file too, at `~/.claude/.claude-code-multi-account.json`.

- An entry of `directories` is expanded against `home`, and a bare `~/` is `home`. `~user`, a bare `~` and relative paths are
  invalid. On Windows, `\x` and `C:x` are not absolute, and `~\` works like `~/`.
- `priority` is a number whose value is an integer between -(2^53-1) and 2^53-1 inclusive. `2.0` is fine. `1.5`, `1e400` and
  strings are not.
- `pool` is a pool name (A2). Any other value, of another type or against the grammar, does not make the file invalid. It counts
  as if there were none, and `specFile` returns it as it is.
- `login`, if present, MUST be a login (B2). It is who the home is meant for.
  - Without it a claim or marker would start billing someone else when the home is signed in to another account.
  - `resolve()` compares it (A4).
  - `confirmLogin(ref)` records the current login there and returns `{login}`.
  - It is `LOGIN_UNKNOWN` (path: the global config) when nobody is signed in or that cannot be read.
  - A tool SHOULD call it when an account is first used with a login, or when the user confirms a new one.
- The other identity of an account (email, organization, plan) is never stored here. It is read live from Claude Code's own files.
- Unknown keys are preserved on write, so other tools can extend the file.
- The file is read as strict UTF-8 JSON, nested at most 100 levels deep (the top-level object is level 1).
  - A spec file that is absent has no claims.
  - A spec file that is present and is not a regular file (after following links; a directory, a dangling link, an unreadable
    file, a link loop), is not valid UTF-8 JSON, is not an object, has `version` other than `1`, has an invalid `directories`
    entry, an invalid `priority` or an invalid `login`, or is nested too deeply is **invalid**.
  - Addressing that would need to consult it fails with `SPEC_FILE_INVALID` naming the file; `list()` reports the account with the
    error.
  - An invalid spec file is never silently skipped, because skipping it can silently change which account a directory resolves to.
- Spec files are read lazily: A4 step 2 loads every account's spec file the first time the walk needs claims. It goes in order
  `default` then names, over `ok` accounts, and the first invalid file fails.
  - Env, config-dir and marker bindings read only that of the account they bind, for its `login`. An invalid one is
    `SPEC_FILE_INVALID` for a marker, as for a claim, and else the warning `LOGIN_UNKNOWN` ([A4](#the-login-it-is-meant-for)).
  - B6 reads all of them.
- Writes follow the file safety rules ([below](#file-safety-rules)).

### Reading and editing the spec file

Tools should not reimplement the validation and the safe write above ([A3](#a3-the-accounts-spec-file)) and
[below](#file-safety-rules). Four operations do it.

All apply the account gate (A2; `default` is allowed) and work on the account's own file, so for an alias group the file is the
same whichever name is used.

- `specFile(name)` returns the validated object verbatim (unknown keys included), `null` if the file is absent, and fails with
  `SPEC_FILE_INVALID` if it is invalid.
- `updateSpecFile(name, patch)` merges the top-level keys of `patch` (an object) into the file: a key with a value sets it, a
  `null` value removes the key.
  - It runs under the file safety rules, starts from `{"version": 1}` when there is no file, preserves unknown keys, and returns
    the new object.
  - It refuses with `SPEC_FILE_INVALID` if the existing file is invalid, and with `INVALID_ENTRY` if the merged object would be
    invalid by the rules above (a bad `version`, `priority` or `directories` entry, too deep, a non-object patch) or the patch
    holds what JSON cannot (NaN, infinity, a value that holds itself); in all these cases nothing is written.
  - It never writes something `specFile` would then reject.
- `claim(name, dir)` adds a directory to the account's `directories`.
  - `dir` is an absolute path or starts with `~/` (anything else is `INVALID_ENTRY`); it is lexically normalised.
  - It is stored as `~/<rest>` when it is at or below `home` (`~/` for `home` itself, with `/` separators even on Windows) and as
    the absolute path otherwise.
  - If another account (counting an alias group once) already claims the same directory, it fails with `CLAIM_CONFLICT` (path: the
    normalised directory) and writes nothing; when the other accounts cannot be listed it is `IO_ERROR` (A2).
  - Directories are compared by identity when they exist, else by normalised path (with the case folding of the filesystem).
  - An invalid spec file in another account is `SPEC_FILE_INVALID`.
  - The lock is that of the account's own file, so of two accounts that claim one directory in the same moment both can succeed.
  - `resolve` then says `CLAIM_CONFLICT`.
  - If the account already claims the directory (by the same comparison) nothing is written.
  - The result is `{directories}`, the account's list afterwards.
- `unclaim(name, dir)` removes every entry that is the same directory by that comparison, writes only if something was removed,
  never creates a file, and returns `{directories}`.

### File safety rules

These hold for every file that the spec defines. [SPEC.md, 8](../SPEC.md#8-writing-shared-files) has them: the lock, taking over a
stale one, the temporary file, the slot lock, and looking again. The libraries add this.

#### The lock

- The layout is the one of `proper-lockfile`, which Claude Code uses: a directory `<file>.lock`.
- A lock whose mtime is more than 10 s old is stale.
- The lock is named after the path as the spec names it, never after a link target, so every conforming tool locks the same name
  for the same file. An example is `<account>/.claude-code-multi-account-state.json.lock`. A tool that resolves links first (such
  as `proper-lockfile` itself) does not exclude us on a symlinked file.
- The spec does not prescribe a retry policy. An implementation MAY retry while the lock is held, but MUST bound the retries, by
  count or time. Giving up is the error `LOCK_BUSY`. The bound is for the whole operation, not for each lock that it takes.
- Release removes the lock unconditionally. So an operation that outlives the stale window can remove a lock someone else took
  over. The operations here are short and this is accepted.
- A lock that cannot be removed is not an error. The operation has the result it would have had, and the lock is stale after 10 s.

#### Taking over a stale lock

Without the lock `<lock>.takeover`, two that see the same stale lock can both go on: the second removes the fresh lock of the
first.

- Each time the contract says that the lock is busy, it is `LOCK_BUSY` (path: the lock), and the retries go on. It is never a raw
  `EEXIST`.
- What remains: a takeover that was killed, or stood still for more than 10 s between two of its steps, leaves the same race for
  its own directory. `adopt` therefore also checks what it has moved (B7).

#### Writing

- A path that is a symlink is read once and its target is written (one hop), as Claude Code does. The link itself is never
  replaced.
- A link whose target is missing counts as an absent file and is written through. The account's spec file is the exception: there
  such a link is invalid, so its writers refuse.
- `~/.claude` itself is created (mode 0700) by a writer of the spec file or of the account's state file (B5) when it is missing
  and `default` is used by the rule in A2, so there is a `~/.claude.json`. It is removed again when nothing is written. It is not
  created in place of a dangling link, or where Claude Code has not run: that is `IO_ERROR`.
- The temporary file is `<file>.tmp.<pid>.<12 random hex>` in the same directory, opened with `O_CREAT|O_EXCL`, mode 0600.
- The rename has replace semantics: `rename(2)`, or `os.replace` in Python. `os.rename` fails on Windows when the target exists.

#### Looking again under the lock

An operation may have to wait for its lock, and what it saw before can be different by then.

This rule holds for every operation that takes a lock: that of a file (this section), of the aliases (A2) or of the slot (B7).

- Once it has the lock, it looks again at everything it decides on: what a reference leads to, who is signed in, which names there
  are, what other accounts claim, the state of the slot, what is at the places it writes to or moves.
- **A lock in `~/.claude` needs the slot lock too.** `~/.claude` can be a link, and `activate` and `adopt` make another directory
  of it while its path stays the same.
  - The lock, the file that is read and the file that is written would then be in different homes.
  - So an operation whose lock is in `~/.claude`, by that path (compared as text first) or by another one of the same directory
    (device and inode), takes `~/.claude-slot.lock` (B7) first and the lock of its file second, holds both, and releases them in
    the other order.
  - These are the writers of the spec file, and of the state file in the account's directory (B5).
  - The order is always the slot first, and `adopt` and `activate` take no other lock, so nobody waits in a circle.
- **Where the home directory is not writable, a writer goes on without the slot lock, unless it writes through a link
  `~/.claude`.** That is common in containers that mount only `~/.claude`.
  - When the slot lock cannot be made or taken over because of `EACCES`, `EPERM` or `EROFS`, only the lock of the file is taken.
  - The error stays when the path of the lock is in `~/.claude` and that is a link, or cannot be looked at (`lstat`, after the
    slot lock failed). It is `IO_ERROR` (path: the slot lock), and nothing is written. Somebody else can be able to switch the
    link, such as a process outside a sandbox in which the home directory is read-only.
  - The account in the slot can be written there by its own name, whose path does not go through the link, and so by a name that
    follows `~/.claude` (A2) when the account has a name of its own.
  - Any other error, and a lock that somebody holds, counts as ever, and `adopt` and `activate` always need the slot lock.
- It makes all its checks again on that, in their order and with their errors. Nothing that was read before the lock is used any
  more, a listing or the time of the clock included.
- The checks are also made before the lock, so that an operation that must fail does not wait or write.
  - That look can fall in the middle of somebody else's change and give an error that fits only this moment.
  - Nothing is changed then, and the same call gives the right answer afterwards.
  - `adopt` and `activate` do not leave it at that, since the user would be told to repair a slot that is only being switched:
    when their first look fails, they take the lock all the same and look again, and that error counts.
  - `SLOT_UNSUPPORTED`, `INVALID_NAME` and `RESERVED_NAME` are the same at any moment and are given at once.
  - When somebody else keeps the lock it is `LOCK_BUSY`, and when it cannot be made for another reason, such as a home directory
    that is not writable, it is the error of the first look.
- `~/.claude` that has to be made for a file in it (see Writing) is made after the first look and after the slot lock, and before
  the lock of the file, which is in it. The second look finds it.
- When what it sees now belongs under another lock, it releases this one and starts again.
  - That happens when the reference leads to another home or somebody else is signed in.
  - Another lock is one in another directory.
  - Comparing the paths is enough only because of the slot lock above.
  - An operation starts at most 10 times. Then it is `LOCK_BUSY` (path: the last lock).

`create`, `publishUsage` and the hop records of `moveSession` decide nothing under a lock: they make what must not be there yet,
or replace a whole file.

#### Length of JSON files

A file that the spec reads as JSON, its own or Claude Code's, is read up to 64 MiB (67108864 bytes).

- A longer one counts as a file that is not valid JSON, by every rule that exists for such a file.
- No operation writes a longer spec file: `updateSpecFile` and `claim` refuse with `INVALID_ENTRY` where they would.
- Transcripts are not affected.

No operation writes NaN or infinity. A number of an existing file that a double does not hold, such as `1e999`, is written back
as it was, or the write is refused with the code of an invalid file.

#### File system errors

Any unexpected filesystem error (one the spec does not name) surfaces as `IO_ERROR` with the path, never as a raw platform error.

In an operation that writes, only `ENOENT` and `ENOTDIR` mean that something is not there.

- Any other failure to look at something the operation depends on is `IO_ERROR` (path: what could not be looked at), before
  anything is changed.
- A loop of links (`ELOOP`) is such a failure too.
- This covers what handover and move copy or replace (B4), the entry of a new name in `create`, `adopt`, `addAlias` and
  `renameAlias`, the directory of the lock of the aliases, and the limits file in `clearLimited`.

`renameAlias` and `removeAlias` look at `~/.claude` and at the entry of every other name, to see whether it links to the name that
goes.

- An entry that `lstat` cannot look at, and a link whose `readlink` fails with anything but `ENOENT`, is `IO_ERROR` (path: that
  entry).
- An entry that is missing or is no link is passed over.

## A4. Addressing

*Stable*

The steps, the markers and the claims are in [SPEC.md, 4](../SPEC.md#4-which-account-applies). This section adds the inputs, the
result and the codes.

`resolve(inputs, options)` decides which account applies.

Libraries MUST take everything as explicit inputs and never read process globals on their own; the convenience wrapper that fills
them from the process is separate.

- **Inputs:** `env` (map), `cwd` (absolute path, or a value that says it is gone: the working directory of a process can be
  deleted), `home`, `platform` (`linux`, `darwin`, `win32`). Names in `env` are compared exactly on every platform (see below for
  Windows).
- **Options:** `trustRepoMarkers` (default `false`), `ignoreHookEnv` (default `false`), `ceilingDirs` (default none).
  `ignoreHookEnv` is for the shell hook that set the variables itself. A status line or any tool running inside a `claude` that
  was started from such a shell MUST NOT set it, because it would ignore the `CLAUDE_CONFIG_DIR` that `claude` obeys.

### The names of variables on Windows

Windows finds a variable whatever its case, and so does Claude Code, since Node does.

- A copy of the environment as a map does not.
- So on `win32` the process wrapper gives every variable in the table below its usual spelling in `env`, and takes other spellings
  of it out.
- This also holds for an environment that the caller gives to the wrapper.
- When there are several spellings, the exact one wins, also when it is empty, then the first in the order of the environment.
- Case is that of ASCII letters.
- Other variables stay as they are.
- `applyEnv` compares names in the same way there, so it is given the environment of the process and takes every spelling out.

These are all variables that the library reads in `env`:

| Variable | For |
|---|---|
| `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_MULTI_ACCOUNT`, `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE` | Which account applies (A4) |
| `CLAUDECODE` | Whether this runs inside Claude Code (A4) |
| `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE`, `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD`, `ANTHROPIC_PROFILE`, `CLAUDE_SECURESTORAGE_CONFIG_DIR` | What replaces the login (`overriddenBy`) |
| `CLAUDE_CODE_CUSTOM_OAUTH_URL` | The same, and the name of the global config and keychain item (A1) |
| `CLAUDE_CODE_FORCE_WINDOWS_CREDMAN` | Where the login is on Windows (B1) |
| `USER` | The keychain item on macOS (B1) |
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, `APPDATA`, `LOCALAPPDATA` | The OS directories (B1) |

The process wrapper itself also reads `HOME`, on Windows `USERPROFILE`, for `home` (A2), and finds the latter in any case.

### Step 0: normalise env

For each of `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_MULTI_ACCOUNT`, `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`, in that order, a value that is
the empty string is treated as unset, with one `EMPTY_ENV` warning per variable.

- Claude Code also treats an empty `CLAUDE_CONFIG_DIR` as unset (seen with 2.1.355).
- No other variable gets this treatment: the login-override variables ([Result](#result)) count as set only when something is left
  after trimming, without a warning, except `CLAUDE_SECURESTORAGE_CONFIG_DIR`, which counts when defined (A1).
- If `ignoreHookEnv` is set and `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE=hook`, both `CLAUDE_CODE_MULTI_ACCOUNT` and `CLAUDE_CONFIG_DIR`
  are treated as unset, without a warning.
- This lets a shell hook recompute the binding on `cd` without being stuck on its own earlier export.

### Step 1: env

`CLAUDE_CONFIG_DIR` is what `claude` actually obeys, so it is the source of truth. Checks run in this order.

1. A `CLAUDE_CODE_MULTI_ACCOUNT` that is set and is not a reference (A2) is `INVALID_NAME`, even when
   `CLAUDE_CONFIG_DIR` is set.
2. Map `CLAUDE_CONFIG_DIR`, if set, to an account (table below).

3. If both are set: they agree when the mapped account is the same account as the named one (the same name, two members of one
   alias group, or one of the homes of an account).

   - If they do not agree, then when the named account is not `default` and `CLAUDE_CONFIG_DIR`, normalised as in row 3 of the
     table, equals that name's canonical path, the answer is the account gate result for that name (`ACCOUNT_NOT_FOUND` or
     `ACCOUNT_UNAVAILABLE`), because the variables agree and the account is the problem.
   - Otherwise it is `ENV_CONFLICT` (a mapping to `null` never agrees).
   - When they agree the result is the mapping (`source: "config-dir"`).
   - When the named one cannot be followed (A2) the answer is that `IO_ERROR`, whatever the mapping says.

4. If only `CLAUDE_CONFIG_DIR` is set, the mapping is the result (`source: "config-dir"`).

5. If only `CLAUDE_CODE_MULTI_ACCOUNT` is set, it names the account (`source: "env"`); an undiscovered one is `ACCOUNT_NOT_FOUND`
   and a dangling or unreadable one `ACCOUNT_UNAVAILABLE`.

   - `claude` itself ignores this variable, so with `CLAUDE_CONFIG_DIR` unset it runs as `default`.
   - When the named account is `default` or in `default`'s alias group, the result is `applied: true`.
   - Otherwise the answer depends on context.
   - If `env.CLAUDECODE` is exactly `"1"` (the process is inside `claude`, which sets it for its children), the selection was
     never applied and the result is `ENV_CONFLICT`.
   - Otherwise the result is that account with `applied: false` and the warning `ENV_NOT_APPLIED`, so a reporter can show "work
     (not applied)" and a launcher knows it must apply `launchEnv`.
   - A launcher that is told which account to use calls `env(name)` and does not `resolve()`: inside a `claude` started from the
     user's shell (for example from its Bash tool) a stale `CLAUDE_CODE_MULTI_ACCOUNT` would otherwise give `ENV_CONFLICT`.

#### Mapping `CLAUDE_CONFIG_DIR`

Mapping a `CLAUDE_CONFIG_DIR` value `v`, first match wins.

- Rows 1 to 4 range over discovered named accounts with state `ok`; rows 5 and 6 add `default`, and row 6 tries named accounts in
  name order before `default`.
- A relative `v` matches no row and is `foreign`.

| Condition | `account` | `canonical` | `reason` |
|---|---|---|---|
| `v` equals the canonical path of a discovered account (compared as given: a value in another Unicode form is another text, and not canonical. Claude Code normalises it to NFC (A1), so it reads the NFC directory, except for `.claude.json`) | that name | `true` | `null` |
| `v` normalised as below, on a case-insensitive filesystem also only case-insensitively, equals `$HOME/.claude-<alias>` of a managed home | that name | `false` | `alias-path` |
| `v` lexically normalised (absolute, separators collapsed, no trailing separator, NFC) equals one | that name | `false` | `not-normalized` |
| Same, but only case-insensitively (ASCII fold), on a case-insensitive filesystem | that name | `false` | `case-mismatch` |
| `v` normalised equals `$HOME/.claude` (the directory need not exist) | `default` | `false` | `default-via-config-dir` |
| `realpath(v)` equals `realpath` of an account's config home | that name | `false` | `resolved-target` |
| `v` normalised is the path of a managed home that is a directory which can be looked into (A2), but has no name | its id | `true` when `v` is exactly that, else `false` | `null` or `not-normalized` |
| Otherwise | `null` | `false` | `foreign` |

Every non-canonical result carries the warning `NON_CANONICAL_CONFIG_DIR`: on macOS it is a different login than the canonical
path, and `default-via-config-dir` also uses a different global config file.

- A foreign directory is reported, not rejected.
- `detect` calls its kind `custom` (A1).

### Step 2: directory binding

Walk from `cwd` upward to the filesystem root, stopping early after any directory in `ceilingDirs` (entries are lexically
normalised and compared with the case folding of the filesystem).

`cwd` is used as given, after lexical normalisation; the process wrapper fills it from the physical working directory
(`realpath(".")`), never from `$PWD`.

At each level the marker is looked at first (`source: "marker-file"`), then the claims (`source: "claim"`). The nearest level
wins, and a binding never falls back: an invalid marker, a missing account or a conflict is the answer, not a reason to look
further up.

#### Claims

If any account claims `<dir>`, it binds (`source: "claim"`).

- Directories are compared by identity (device and inode after following links), so `~/dev` and `/home/p/dev`, case variants, and
  links to the same directory all match.
- Claims that do not exist are ignored.
- Only the representative of an alias group claims.
- Two accounts claiming the same directory is `CLAIM_CONFLICT` (path: the level's directory), raised only when the walk reaches
  that level; `list()` reports all conflicts.

#### When `cwd` is gone

When `cwd` is gone, there is nothing to walk.

- With more than one account that is listed (A2) and `ok`, counting an alias group once, the answer is the error
  `CWD_UNAVAILABLE`, since the directory may have belonged to any of them.
- Otherwise it is step 3 with the warning `CWD_UNAVAILABLE`.
- When step 1 decides, `cwd` is not looked at.

#### A level that cannot be looked at

This is a level where `lstat` of the marker path fails with anything but `ENOENT` and `ENOTDIR`.

Its marker and claims are then not known.

- For `cwd` itself, with more than one account that is listed and `ok`, it is the error `CWD_UNAVAILABLE`, as when `cwd` is gone.
  Otherwise the walk goes on, and the result has the warning `CWD_UNAVAILABLE`.
- For a level further up, the walk goes on. With more than one such account the result has the warning `MARKER_UNKNOWN` (path: the
  marker path of the nearest such level, once).
- A level above the one that decides is not looked at.
- When the walk goes on and the directory of the level itself can be looked at with `stat`, a claim on it still decides. That one
  is known.

#### Marker parsing

[SPEC.md, 4](../SPEC.md#4-which-account-applies) has the content of a marker. Every error in it is `MARKER_INVALID` (path: the
marker).

- The entry is followed if it is a link. A dangling link counts as no marker.
- A link that cannot be followed for another reason than `ENOENT`, `ENOTDIR` or `ELOOP` is `MARKER_INVALID`, like a file that
  cannot be opened. In a git working tree it is ignored like any marker there.
- A directory is ignored. It may be an unrelated `~/.claude-code-multi-account` account dir from before `code-multi-account` was
  reserved.
- Any other non-regular file (FIFO, device) is `MARKER_INVALID` and is not read.
- A regular file is opened with `O_NONBLOCK`. At most 1024 bytes are read, and a longer file is `MARKER_INVALID`.
- A leading BOM is stripped, and lines are split on `\n` with a trailing `\r` removed. Each line is trimmed of ASCII space, tab,
  CR, VT and FF. Blank lines and lines starting with `#` are skipped.
- No remaining line, or any target that the contract does not name (an empty entry, a trailing comment, a bad entry), is
  `MARKER_INVALID`. So is a syntax error in any entry of a list, and `@pool` in a list.

#### A marker with a list

- It binds the first entry as the account (`account`, `launchEnv`) and reports the whole list as `candidates`, as written.
- Only the first entry must exist. A missing one is `ACCOUNT_NOT_FOUND` with the marker path, a dangling or unreadable one
  `ACCOUNT_UNAVAILABLE`.
- A later entry that is undiscovered, dangling or unreadable does not fail resolution: an unmounted drive behind the second
  account must not break the first. It gives the warning `CANDIDATE_UNAVAILABLE` (path: that entry's account path), one per such
  entry.
- A reference to several homes is `REFERENCE_AMBIGUOUS` (path: the marker) in the first entry and `CANDIDATE_UNAVAILABLE` in a
  later one.
- A list expresses what pools (B6) cannot: a project's own order, since the priority of a pool belongs to the account.
- Claims are always a single account. Choosing among candidates is the caller's job (B6 `pick_from`, `next_from`).

#### Markers in git working trees

A cloned repository can contain a `.claude-code-multi-account` and so pick which account, and therefore which org and billing,
runs its code.

- Unless `trustRepoMarkers` is set, a marker at or below a directory that contains `.git` (file or directory) is ignored.
- A level counts as in a working tree when it or any ancestor level within the walk (the ceiling cuts the lookahead) has `.git`.
- Ignored markers are listed in `ignoredMarkers` (nearest first, with one `MARKER_IGNORED_IN_REPO` warning each), are not read or
  parsed, and a directory marker is skipped silently, not listed.
- Claims are not affected: they are the way to bind repositories, because they live with the account, not with the code.
- A `$HOME` that is itself a git working tree (some dotfile setups) therefore disables every marker below it; use claims or
  `trustRepoMarkers`.

#### Pools

A marker target of `@<pool>` (pool name grammar is the account grammar) is a valid binding in Part A.

- A claim cannot carry a pool, since claims are paths owned by an account.
- The result has `account: null`, `pool: "<pool>"`, `configDir: null`, `canonical: false`, `reason: null`, `exists: false`,
  `aliasOf: null`, `launchEnv: null`, `globalConfig: null`, `candidates: []`, `applied: true`, `source: "marker-file"` and
  `matchedPath` the marker.
- Choosing a member is Part B (B6), and a tool without pools reports the pool rather than failing.

A binding to a missing account is `ACCOUNT_NOT_FOUND` naming the binding's path (the marker file, or the claimed directory), never
a fallback: silently running as the wrong account is the failure this spec exists to prevent.

#### The login it is meant for

When a marker or a claim bound a home whose spec file records a `login` (A3), it is compared with the current one:

| Current login | Result |
|---|---|
| Nothing recorded, equal, signed out, or replaced by the home's settings | Fine |
| The global config is there but cannot be read | Warning `LOGIN_UNKNOWN` (path: the global config) |
| Different | Error `LOGIN_MISMATCH` (path: the spec file) |

When the spec file is invalid (A3), what it recorded is not known, and the check cannot be made. That is the error
`SPEC_FILE_INVALID` (path: the spec file), whoever is signed in and whatever the settings say.

Where a later entry of a marker list would give one of the two errors it gets a warning instead: `LOGIN_MISMATCH`, or
`LOGIN_UNKNOWN` for an invalid spec file, with the same path. `pickFrom` and `nextFrom` (B6) skip such a home, and `pick` and
`next` one with another login.

- For env, config-dir and default it is a warning too: the user chose that home, and starting it is how one signs in again.
- A tool SHOULD ask before it launches one, or refuse when it cannot ask.

### Step 3: default

Nothing matched: `account: "default"`, `source: "default"`. When `default` is in an alias group with a named account (the slot,
B7) it carries `aliasOf: <that account>`.

### Result

```json
{
  "account": "personal",
  "home": null,
  "pool": null,
  "configDir": "/home/user/.claude-personal",
  "canonical": true,
  "reason": null,
  "source": "marker-file",
  "matchedPath": "/home/user/dev/personal/.claude-code-multi-account",
  "exists": true,
  "aliasOf": null,
  "candidates": ["personal"],
  "applied": true,
  "globalConfig": "/home/user/.claude-personal/.claude.json",
  "launchEnv": {
    "set": { "CLAUDE_CONFIG_DIR": "/home/user/.claude-personal", "CLAUDE_CODE_MULTI_ACCOUNT": "personal" },
    "unset": ["CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "CLAUDE_SECURESTORAGE_CONFIG_DIR"]
  },
  "overriddenBy": [],
  "ignoredMarkers": [],
  "warnings": []
}
```

- `account` is a name, or the id of a managed home without one, whatever form the reference had. `home` is the id of a managed
  home, else `null`.
- `configDir` is the account's canonical path. For `default` it is `$HOME/.claude` and is informational only.
  - **Launch with `launchEnv`, never with `CLAUDE_CONFIG_DIR=$configDir`.**
  - For `source: "config-dir"`, `configDir` is the variable's value as given.
- `matchedPath` is the marker file for `marker-file`, the walked directory (not the claim string) for `claim`, and `null` for
  `env`, `config-dir` and `default`.
- `exists` depends on `source`. For `config-dir` it is whether the value is a directory now, so `false` when that is relative,
  missing or not a directory: `claude` creates one that is missing. For a pool it is `false`. For every other result it is `true`
  and nothing is looked at, so also for a `default` without `~/.claude`.
- `candidates` is the ordered list of accounts the binding allows: the entries of a marker list; `[account]` for a single-name
  binding, a claim, env, config-dir and default; `[]` for a pool or a foreign directory. The entries of a marker are references as
  written, also a single one, and `account` is the name the first one means.
- `applied` is `false` only for the `ENV_NOT_APPLIED` result above.
- `globalConfig` is the effective global config path (A1) for the config home that `claude` will use: the account's for every
  source except `config-dir`, where it is derived from the value as given.
  - It is `null` for a pool and for a relative `CLAUDE_CONFIG_DIR`.
  - The account's is that of A2, so for an account that only plain `claude` has used it is `default`'s.
  - The login it is meant for is compared with that file.
- `launchEnv` is the B1 delta for `account`; `null` for a pool or a foreign directory, which has no name to start by. It is always
  complete: a hook exports all of it and never `CLAUDE_CODE_MULTI_ACCOUNT` alone.
- **`launchEnv` and `globalConfig` of one result lead to the same global config file.**
  - A change leads to the file that A1 gives for the `CLAUDE_CONFIG_DIR` it sets, and to that of `default` when it sets none.
  - With `source: "config-dir"`, `launchEnv` is that of `env(account)` when it leads to the same file as the value (compared by
    `key`, A2).
  - Otherwise it is the one that `current` of `detect` has for the value (A2), also when the directory is not there: set
    `CLAUDE_CONFIG_DIR` to the value as given, set `CLAUDE_CODE_MULTI_ACCOUNT` to the name of `account`, or when that is `default`
    and `~/.claude` leads to a named account, to that name, unset it for a managed home, and unset what `env` always unsets.
  - So `CLAUDE_CONFIG_DIR=$HOME/.claude` is kept, except in a `managed` slot, where plain `claude` reads the same file.
  - On macOS the same global config file is not always the same login, since the keychain item is named by the text of the path
    (A2).
  - With `CLAUDE_CONFIG_DIR` set to an alias link or another spelling, this `launchEnv` changes it to the canonical path, and so
    to another login.
  - Use `launchEnv()` (B1) to stay on the login in use.
- `overriddenBy` lists, in this fixed order, those that apply: `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`,
  `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`,
  `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE`, `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD`, `ANTHROPIC_PROFILE`,
  `CLAUDE_SECURESTORAGE_CONFIG_DIR`, `CLAUDE_CODE_CUSTOM_OAUTH_URL`, `apiKeyHelper`.
  - A variable applies when its value in `env`, or in the `env` object of `<config home>/settings.json`, is not empty after
    [trimming](#reading-settingsjson), each listed once.
  - The value in the settings goes first, also when it is empty: Claude Code puts it in place of the other.
  - The six `CLAUDE_CODE_USE_*` variables count only when truthy (trimmed, case-insensitive `1`, `true`, `yes`, `on`).
  - `CLAUDE_SECURESTORAGE_CONFIG_DIR` counts in `env` when defined, even empty. When the settings have it, only they count: it
    applies when it leads to another directory than `<config home>` (by `configDirKey`, A2). There an empty value means
    `~/.claude`, only blanks count as not there, and a relative path is always another one.
  - `CLAUDE_CODE_CUSTOM_OAUTH_URL` counts when non-empty, in `env` only.
  - `apiKeyHelper` applies when `settings.json` sets a non-empty string, which is not trimmed.
  - How the file is read is [below](#reading-settingsjson).
  - For a foreign directory the settings file is inside the given value; for a pool nothing is read.
- `warnings` holds codes; for a resolved named account whose name is reserved it includes `RESERVED_NAME`, and
  `CONFIG_DIR_REDIRECTED` when the settings in `configDir` say so (A1).

#### Reading `settings.json`

What replaces a login is read as Claude Code reads it (seen with 2.1.356), here and wherever this spec asks whether the settings
replace the login (A2 references, B2, B5).

A value in `env` that is no string counts as the text that JavaScript makes of it:

| Value | Text | A key or token applies | A switch (`CLAUDE_CODE_USE_*`) is on |
|---|---|---|---|
| `1`, `1.0` | `1` | yes | yes |
| Any other number, `0` too | not empty | yes | no |
| `true` | `true` | yes | yes |
| `false`, `null` | `false`, `null` | yes | no |
| An object | not empty | yes | no |
| `[]` | empty | no | no |
| Another list | the texts of its entries with `,` between them, `null` as empty | when that is not blank | when that is a word for yes, as for `[1]` |

- **Trimming** takes these characters from both ends, and no others, as `trim()` of JavaScript does: U+0009 to U+000D, U+0020,
  U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000 and U+FEFF. These are the blanks. U+001C to U+001F,
  U+0085, U+180E and U+200B are not, though the trim functions of some other languages take them. It is the same for a value from
  the environment.
- The whole file counts as not there when it is not a JSON object, when `env` is there and is not an object, or when
  `apiKeyHelper` is there and is not a string. `null` is neither.
- Some other settings with a wrong type have the same effect in Claude Code, `permissions` and `model` for example. This spec
  does not follow those.
- One byte order mark at the start is dropped. With that of UTF-16LE (`FF FE`) the file is UTF-16LE, else it is UTF-8. A byte
  that is not valid is replaced and is no error. In UTF-16LE an odd last byte is dropped. This is only for this file.

### Error and warning codes

Errors carry `code`, a human `message` and, where relevant, `path`.

- A warning is an object `{code, message, path?, target?, state?}`. Only `CONFIG_DIR_REDIRECTED` has a `target`, and only
  `ACCOUNT_UNAVAILABLE` a `state`. Conformance compares these three.
- The error `CONFIG_DIR_REDIRECTED` has a `target` too, under the same conditions. The message of `ACCOUNT_UNAVAILABLE` has the path.
- In every `warnings` list, those without a path come first, in the order they are found, and those that name a path follow,
  sorted bytewise by path and then by code.

| Code | Kind | `path` | When |
|---|---|---|---|
| `INVALID_NAME` | error | none | Not a reference, or not a name where only a name will do, or `default` where only a named account is allowed (B7) |
| `RESERVED_NAME` | error on create, warning on discovery and resolve | none | A2 |
| `ACCOUNT_NOT_FOUND` | error | The marker file for a marker binding, the claimed directory for a claim. Else `$HOME/.claude-<name>` for a name, the directory in the homes directory for a home id, none for a login or an account object without a directory | Env or binding names an undiscovered account, or a pool of which no member can be used (B1 `launchEnv`) |
| `ACCOUNT_UNAVAILABLE` | error, warning from `launchEnv` with `state` | The account entry. For a home id, where its aliases lead, or its entry in the homes directory | Account entry, or for a home id without a name its entry in the homes directory, is dangling or unreadable. As a warning also for `conflict`: its claims could not be read (B1). For `state` `gone` a program need not stop or say it again. `findSession` (B4): the account of `lastOn` or `on` cannot be read, with the path that cannot |
| `CLAUDE_NOT_FOUND` | error | `~/.claude` | `detect`: Claude Code has not been used here (A2) |
| `CWD_UNAVAILABLE` | error or warning | none | The working directory is gone or cannot be looked at. An error when more than one account could apply (step 2) |
| `ACCOUNT_EXISTS` | error | the entry or alias file that has the name | `create` or `adopt` on an existing entry, `addAlias` or `renameAlias` to a name in use |
| `REFERENCE_AMBIGUOUS` | error | the marker for a marker binding, else none | An account means several homes or organizations (A2) |
| `ALIAS_CONFLICT` | error | `$HOME/.claude-<name>` | macOS: an alias file and another directory have the name (A2) |
| `HOME_NOT_MANAGED` | error | none | An alias operation on another home (A2) |
| `LAST_ALIAS` | error | none | `removeAlias` (A2) |
| `ALIAS_IN_USE` | error | the other alias's link | `renameAlias`, `removeAlias` (A2) |
| `LOGIN_MISMATCH` | error for a marker or claim, else warning | the spec file of the home | Step 2 |
| `LOGIN_UNKNOWN` | error from `confirmLogin`, else warning | the global config that was read, or the spec file when that is invalid | A3, step 2 |
| `ENV_CONFLICT` | error | none | Step 1.3 and 1.5 |
| `MARKER_INVALID` | error | the marker | Marker parsing |
| `CLAIM_CONFLICT` | error | the walked directory; for `claim`, the directory to be claimed | Step 2.2 |
| `SPEC_FILE_INVALID` | error | the spec file | A3 |
| `INVALID_SESSION_ID` | error | none | B4 |
| `SAME_ACCOUNT` | error | none | B4 |
| `SESSION_NOT_FOUND` | error | none | B4 |
| `SOURCE_BLOCKED` | error | the link in the source | B4 step 4: the session, or its newest copy, is behind a link |
| `SESSION_LIVE` | error | none | B4, B7: a live session, or an unknown one without `force` |
| `SESSION_EXISTS` | error | none | B4 |
| `DESTINATION_BLOCKED` | error | the destination parent | B4 step 6 |
| `SESSION_DIVERGED` | error | the destination transcript | B4 `fastForward` |
| `INVALID_SESSION_REF` | error | none | A6 |
| `STATE_FILE_INVALID` | error | the state file; the global config when that cannot be read, so the login is not known | B5 |
| `INVALID_ENTRY` | error | none. For a `cwd` the value as given | B5, A3. Also a path that is not absolute: `configDirKey`, `accountAt`, `accountOfFile` (A2), `lastOn` of `findSession` and the `cwd` of `sessionsFor` and `sessionsForAll` (B4), and the transcript and `configDir` of `organizationsOf` (B8). And two accounts for one session in `findSession` (B4) |
| `SLOT_UNSUPPORTED` | error | none | B7 |
| `SLOT_STATE` | error | none, `~/.claude` for an alias operation | B7, A2 |
| `SLOT_CONFLICT` | error | `~/.claude/.claude.json` | B7 |
| `SLOT_TARGET_INVALID` | error | the offending file | B7 |
| `LOCK_BUSY` | error | the lock | A3 file safety rules |
| `IO_ERROR` | error | the path | Any unexpected filesystem error, and a directory that cannot be listed where the answer depends on it (A2) |
| `EMPTY_ENV` | warning | none | Step 0 |
| `ENV_NOT_APPLIED` | warning | none | Step 1.5 |
| `NON_CANONICAL_CONFIG_DIR` | warning | none | Step 1 mapping, any `reason` |
| `NOT_A_DIRECTORY` | warning | the entry | Discovery |
| `NAME_NOT_USABLE` | warning | the directory | `list`, `detect`: Claude Code has run on it and its name does not match the grammar or is `default` (A2) |
| `CONFIG_DIR_REDIRECTED` | warning, error of `findSession`, `planMove` and `moveSession` | the settings file | The account's settings set `CLAUDE_CONFIG_DIR` (A1), to `target`: `list`, `detect`, `resolve`, `launchEnv`. As an error: the session was looked for in that account, and its sessions are in `target` (B4), or it was to be moved to that account (B8) |
| `CONFIG_DIR_MISSING` | warning | the value as given | `detect`: `CLAUDE_CONFIG_DIR` is relative or names no directory (A2) |
| `LISTING_FAILED` | warning | the directory | `detect`, `list`: it is there but cannot be listed, so accounts may be missing (A2) |
| `DEFAULT_UNUSED` | warning | none | `launchEnv`: nothing decides, there are named accounts, and `default` is not used, so Claude Code will ask for a sign-in |
| `MARKER_UNKNOWN` | warning | the marker path that could not be looked at | Step 2: a level above `cwd` cannot be looked at, and there are several accounts |
| `MARKER_IGNORED_IN_REPO` | warning | the marker | Step 2 |
| `CANDIDATE_UNAVAILABLE` | warning | the entry's account path, none for a home id or a login | Step 2, a later marker list entry that is not an `ok` account |

## A5. Why this and not the alternatives

This section is in [BACKGROUND.md](BACKGROUND.md#why-this-and-not-the-alternatives).

## A6. Session references

*Stable*

[SPEC.md, 2](../SPEC.md#2-where-accounts-are) has the form `<account>:<session id>` and the grammar of the id, which is that of
B4. An example is `personal:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10`. `<account>` is a reference of A2.

- Neither grammar allows `:`, so a reference splits at its first `:` without ambiguity.
- A Windows path such as `C:\x` is never a reference: `C` is not a valid name and `\` is not valid in an id.
- `parseSessionRef(s)` returns `{account, sessionId}`. A string without `:`, or whose parts fail their grammars, is
  `INVALID_SESSION_REF`. Nothing is trimmed or case folded.
- `formatSessionRef(account, sessionId)` returns the string, with the same checks.
- Both are pure: they never touch the filesystem and do not apply reservation.

When `<account>` is an account with several homes, it means the one that holds `<id>.jsonl` and not behind a link (B4 step 4).
None is `SOURCE_BLOCKED` when one has it behind a link, else `SESSION_NOT_FOUND`, or `IO_ERROR` when that cannot be seen.

- For `planMove` and `moveSession` it is `SOURCE_BLOCKED` too when another home of the account has a newer one behind a link.
- Several are `REFERENCE_AMBIGUOUS`.
- Within an alias group (A2, B7) `default:<id>` and `<slot account>:<id>` name the same file, so a tool that stores a session
  reference SHOULD use the home id, or else the group representative's name, and the account and organization uuids it knows (B8
  does).
- A reference is never used as a file name, because `:` is not allowed in Windows file names.

## B1. Env and paths

*Stable. Provisional: `launchEnv()`*

What to change in the environment is in [SPEC.md, 3](../SPEC.md#3-starting-claude-code-as-an-account).

### The change for an account

`env(name)` returns the delta to launch as an account.

- It does not check that the account exists, and with a mistyped name Claude Code starts signed out in a new directory.
- To start an account that exists, take the `launchEnv` of the object that `selectAccounts` gives.
- It answers a question about the name and not about this process, so `CLAUDE_CONFIG_DIR` in the environment does not change it.
- The `launchEnv` of an account object does look at it (A2, development container).
- plain account: set `CLAUDE_CONFIG_DIR` to the canonical path and `CLAUDE_CODE_MULTI_ACCOUNT` to the
  name;
- managed home: set `CLAUDE_CONFIG_DIR` to its path and unset `CLAUDE_CODE_MULTI_ACCOUNT`. The path says which home it is, and
  an alias in the variable would be wrong after a rename;
- `default`, and an account that `~/.claude` leads to and that has no global config of its own, unless the slot is `managed` (A2):
  unset `CLAUDE_CONFIG_DIR`, set `CLAUDE_CODE_MULTI_ACCOUNT=default`;
- always: unset `CLAUDE_SECURESTORAGE_CONFIG_DIR` and `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`; a shell hook
  then sets `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE=hook` itself.

`unset` is sorted bytewise without duplicates.

A shell hook or launcher applies the whole delta, never `CLAUDE_CODE_MULTI_ACCOUNT` alone, since `claude` ignores that variable
(A4 step 1.5).

`env` does not touch the login-replacing variables unless called with `clearAuthOverrides`, which also unsets
`CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`,
`CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE`, `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD` and
`ANTHROPIC_PROFILE`.

- It reports what remains as A4's `overriddenBy` does; a key set in the account's `settings.json` stays reported because an env
  delta cannot clear it.
- `env` looks up where a name leads, but does not require a name or home id to exist and ignores reservation.
- A name that is not there is taken as given, but one that is not found while the home directory, or on macOS the directory with
  the alias files, cannot be listed is `IO_ERROR` (A2), here and in `credentialLocations`.

### Credential locations

`credentialLocations(name, platform)` returns the ordered list of places Claude Code looks.

For an account that `~/.claude` leads to and that has no global config of its own, unless the slot is `managed` (A2), they are
those of `default`, since it is started as `default`: the keychain service without the hash, and the file in `$HOME/.claude`.

- Linux: `[{file: "<config home>/.credentials.json"}]`.
- macOS: `[{keychain: {service, account}}, {file: ...}]`. `service` per A2 with the OAuth suffix; `account` is `$USER` if set and
  non-empty, else the OS user name (the process wrapper reads it from the OS user database, the passwd entry on POSIX, not from
  the environment), replaced by `claude-code-user` if absent or if it fails `^[a-zA-Z0-9._-]+$`.
- Windows: `[{file: ...}]`, or `[{credentialManager: {}}, {file: ...}]` when Credential Manager is in use (the target name is not
  yet verified, so the item carries no fields).

### How to start Claude Code

`launchEnv(options)` answers how to start Claude Code in the working directory.

- It takes the inputs and options of `resolve` and returns `{set, unset, account, source, candidates, warnings, overriddenBy}`.
- The table looks at the environment after A4 step 0. The first row that matches decides:

| Case | Change |
|---|---|
| `resolve` gives an error | That error |
| `CLAUDE_CONFIG_DIR` is set | None, except that `CLAUDE_SECURESTORAGE_CONFIG_DIR` is unset |
| The result is `default`, whatever the source, and the slot is `managed` (B7) | The account in the slot by its own path, so that a later switch does not change it in the middle of a conversation |
| `CLAUDE_CODE_MULTI_ACCOUNT`, a marker or a claim | That of the account that `resolve` gives |
| A pool | That of the member `pick` gives (B6). When none is available, the first member in pick order whose login is not another than the recorded one. Without one, `ACCOUNT_NOT_FOUND` (path: the marker) |
| Nothing decides | None, except that `CLAUDE_SECURESTORAGE_CONFIG_DIR` is unset |

- An account's change is its `launchEnv` as `detect` defines it (A2): that of `env(name)` and, without `CLAUDE_CONFIG_DIR`, of the
  result of `resolve`, so an account that only plain `claude` has used is started as plain `claude`.
  - They differ in a `managed` slot, which the third row is about.
  - A plain account with several names is started by the name that was asked for, since on macOS each path has a login of its own.
- A pool member gets the warnings that `resolve` gives an account it is told to use: `LOGIN_UNKNOWN`, `RESERVED_NAME` and
  `CONFIG_DIR_REDIRECTED`. `overriddenBy` and `CONFIG_DIR_REDIRECTED` come from the settings of the member.
- `account` names what is started.
  - It is not always whose login runs: when the result is `default` and `~/.claude` leads to a named account with a global config
    of its own, plain `claude` reads the login of `default` while `account` is that name.
  - For the login that will run, take `current` of `detect` (A2).
- The two rows that say None change nothing else.
- `account` is the name of the account by the rules of `detect`, `null` for a custom directory.
  - `source` is that of `resolve`.
  - `candidates` is that of `resolve`, and for a pool its members in pick order.
  - A marker list gives its first entry, and `candidates` shows the caller that there was a choice.
- `warnings` are those of `resolve` without `ENV_NOT_APPLIED`, since the change applies it, and those below. `overriddenBy` is
  what still replaces the login once the change is made, so `CLAUDE_SECURESTORAGE_CONFIG_DIR` only when the settings have it.
- When `ignoreHookEnv` dropped the variables of a hook, every row also unsets `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_MULTI_ACCOUNT` and
  `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`, unless it sets them. The child would inherit them otherwise.
- **Nothing runs on the wrong login without a word.**
  - A caller MUST NOT start Claude Code after an error.
  - A home directory that is there but cannot be listed, and on macOS also the directory with the alias files, is `IO_ERROR` when
    claims have to be searched, a pool has to be read, or `cwd` is gone.
  - `resolve` goes on there with what it finds.
  - The exception is a reference that cannot be followed, which is `IO_ERROR` for both (A2).
  - When nothing decides, every entry that is not `ok` gives the warning `ACCOUNT_UNAVAILABLE` (path: the entry), since its claims
    could not be read.
  - It is not an error, or a missing drive would stop work that has nothing to do with it.
  - When nothing decides, the slot is not `managed`, `default` is not listed and a named account is, the warning is
    `DEFAULT_UNUSED`.
- Claude Code need not have run before.
- **Why `default` is started in two ways.**
  - When nothing decides, nothing is set, so a standard machine is left as it is, and a tool inside comes to the same answer by
    itself.
  - When `default` was chosen, by a name, a marker, a claim or the user picking it from a list, the change sets
    `CLAUDE_CODE_MULTI_ACCOUNT=default`.
  - Without it, a tool inside could find a marker or claim in the directory and report an account that Claude Code is not running
    on.

### Applying a change

`applyEnv(env, change)` is a pure operation.

- It returns a copy of `env` without the variables in `unset` and with those in `set`.
- A name in both is set.
- On Windows, names compare without case (A4), and the result has the spelling of `set`.
- A library takes the environment in the form that its language has for it.
- Where that is a list of strings, entries that are not changed stay as they are and in their order, also those that are no
  variable, such as `=C:=C:\x` on Windows.

So a tool that supports one account and several does this, and nothing else:

```
claude = detect()
for account in claude.accounts: read(account.configDir)
for entry in claude.unavailable: say that entry.label cannot be read: entry.state
for directory read: delete the records stored from it that are no longer in it
if claude.complete: delete also what cannot be tied to a directory that was read (A2)

change = launchEnv()
run "claude" with applyEnv(env, change)
```

### Accounts as arguments

An account from `detect`, `selectAccounts`, `accountAt`, `accountOfFile`, `findSession`, `accountOfProcess` or `accountOfHook`, or a resolution (the result of `resolve()`), can be
given in place of a reference to the operations that read or write the data of one account: `login`, `identity`, `usage`,
`credentials`, `limits`, `available`, `availableAt`, `markLimited`, `clearLimited`, `liveSessions`, `sessionOfPid`, `sessionsFor`,
`credentialLocations`, `organizationsOf`, and in the list of `locateSession`.

- They then use its `configDir` and `globalConfig`, with no lookup and no gate.
- A name would lead to another global config with `CLAUDE_CONFIG_DIR=$HOME/.claude`, and a custom directory has no name.

Without a `globalConfig` (no account, a pool, a relative directory) `login`, `identity`, `usage` and `credentials` give `null`,
and the others `ACCOUNT_NOT_FOUND`.

`credentialLocations` follows the `launchEnv` of the account object, since a login belongs to how Claude Code is started: with
`CLAUDE_CONFIG_DIR` in `set`, the hash and the file are those of that value in NFC, else those of `default`.

- On Windows its `globalConfig` decides about Credential Manager.
- A resolution to a foreign directory has no `launchEnv`, and its `configDir` is the value.
- By name the operation gives another answer in some places: with `CLAUDE_CONFIG_DIR=$HOME/.claude` on macOS the object of
  `current` has a keychain item with a hash, and `credentialLocations("default")` the one without.

### Accounts to look in

`selectAccounts(names, {logins})` gives the accounts that have a name, or the ones a user chose: without `names` a managed
directory without a name is not in it, and [`detect`](#detect) is the one for everything on the machine. It is for tools that read
what accounts hold (transcripts, sessions, settings).

- It returns a list of account objects with every directory once.
- They are those of `detect` (A2): named or not, the same directory in the same environment is described in the same way.
- It gives accounts with a name, or a managed home by its id, and never a `custom` one.
- Without `names`: every account that is listed (A2) and whose state is `ok`, one per alias group (its representative), `default`
  first, then by name bytewise.
  - Accounts that cannot be reached are left out.
  - A new account is included the next time it is called, once Claude Code has run on it.
  - When the home directory is there but cannot be listed, or on macOS the directory with the alias files, that is `IO_ERROR`
    (path: the directory): a plain list cannot say that something is missing. `detect` can.
- With `names`: evidence is not needed.
  - Each name passes the account gate in the order given, is replaced by its group's representative, and is listed once, at its
    first place.
  - An account gives all its homes, and a login there means the login that the account object shows.
  - That is not always the one an operation by name reads: with `CLAUDE_CONFIG_DIR=$HOME/.claude` outside a slot, `default` is
    found by the login in `~/.claude/.claude.json` and not by the one in `~/.claude.json`.
  - `locateSession` with accounts does the same.
  - A chosen account that is missing or unreachable is an error: leaving it out silently would look like an account with nothing
    in it.
  - An empty list gives an empty list.

Two directories signed in to the same login are both listed, since each has its own sessions and history.

- Spec files are not read.
- `configDir` may not exist for `default`, and `globalConfig` may not exist for any.
- With `logins: false`, `login` and `overriddenBy` are `null` everywhere; an account that is asked for by its login is still
  looked up.

### OS directories

`osDirs(env, home, platform)` returns `{config, state, data}`: the directories where Part B keeps records that span accounts, and
the one with the managed homes (A2).

It is a pure function: it never touches the filesystem.

| Platform | `config` | `state` | `data` |
|---|---|---|---|
| `linux` | `$XDG_CONFIG_HOME`, else `<home>/.config` | `$XDG_STATE_HOME`, else `<home>/.local/state` | `$XDG_DATA_HOME`, else `<home>/.local/share` |
| `darwin` | `<home>/Library/Application Support` | the same as `config` | `<home>/.local/share`, since commands in settings get paths inside a home and many break on a space |
| `win32` | `%APPDATA%`, else `<home>\AppData\Roaming` | `%LOCALAPPDATA%`, else `<home>\AppData\Local` | the same as `state` |

Each is joined with `claude-code-multi-account` using the canonical path's `path.join` for the platform (A2) and normalised to
NFC.

- A variable is used only when it is set, non-empty and absolute by A3's rule for that platform (on Windows a drive letter
  followed by `\` or `/`, so `D:Roam` is not absolute); otherwise it counts as unset and the fallback applies, as the XDG Base
  Directory specification requires for its variables.
- Variable names are matched exactly.
- WSL is `linux`.
- macOS never reads the `XDG_*` variables, so every tool on one machine agrees on one directory.
- A writer creates a missing directory, and any missing parents inside `home`, with mode 0700.
- Only the names Part B reserves live at the top of these directories (`hops/`, `limits/` and `usage/` in `state`, `homes/`,
  `aliases/` and `aliases.lock` in `data`); a tool keeps its own files under `tools/<tool name>/`.

## B2. Logins, identity and usage

*Stable. Provisional: usage and what a status line gives*

What a login is, when it is known and when two are the same is in [SPEC.md, 1](../SPEC.md#1-terms). When to store it is in
[SPEC.md, 5](../SPEC.md#5-what-to-store-about-an-account).

### Login

- `login(name)` returns the login of an account, or `null`.
- `resolveReference` (A2) turns ids back into names.

Both ids are needed: one person's Claude account can belong to several organizations, each with its own plan and limits. The login
is `null` for an account that uses an API key. `null` equals nothing, not even `null`.

A tool that stores or sends which account something belongs to SHOULD use the login, and turn it into a name when showing it.

- A tool that also sends the name does so for display only: a receiver shows its own name for the login when it has one (the first
  that `resolveReference` gives), and the sender's name when it does not.
- Users type names; a name typed on a machine is looked up on that machine.
- The ids are not secret, but they identify a person, so a tool SHOULD NOT send them where the user would not expect it.
- A login says who is signed in, not who is billed when a variable or setting replaces the login (A1).

### Identity

`identity(name)` reads `oauthAccount` from the account's global config file (A1) and returns `{emailAddress, accountUuid,
organizationName, organizationUuid, organizationType, billingType, userRateLimitTier, organizationRateLimitTier}`, under Claude
Code's own field names (a missing key, or a value that is not a string, is `null`).

- It returns `null` when there is no file, it cannot be parsed, or there is no `oauthAccount` object.
- No credential is read, so a status line never triggers a keychain prompt on macOS.

### Usage

`usage(name)` says how much of its limits an account has used, as `{source, fetchedAt, data, windows, limits, stale}`, or `null`
when nobody knows.

- `windows` maps Claude Code's own window keys (`five_hour`, `seven_day`, `seven_day_opus`, ...) to `{utilization, resetsAt}`: a
  percentage or `null`, and an RFC 3339 string or `null`.
- `limits` is Claude Code's own list of meters, each `{kind, scopeKey, percent, resetsAt}`: its `kind` (`session`, `weekly_all`,
  `weekly_scoped`, ...), its short key for what a scoped one is limited to (such as `fable`, else `null`), and a percentage and
  reset as above.
- The list names limits of one model that have no window key of their own, so new models need no change here.
- `[]` means that the source does not say. (It is what the source reports; the entries recorded in B5 are something else.)
- `source` names who said so.
- `stale` is `true` when `fetchedAt` is missing, in the future or more than one hour (3 600 000 ms; exactly one hour is fresh)
  before the caller's `now`.
- A stale answer is still returned, so a caller can show it marked as old.

#### The three sources

A caller of `usage` does not need to know where the numbers come from. Anything that knows them can provide them, by making a
**usage report**: `{source, fetchedAt, windows, limits?}`, where `source` is the provider's own name (not empty) and `fetchedAt`
is the RFC 3339 instant the numbers were true.

- A provider SHOULD include `limits` when it knows them, since a report is used whole and is never filled in from another source,
  and SHOULD give percentages that are not rounded up.
- There are three sources, asked in this order:

1. **The program's own.** An optional function in the inputs, `usageSource({account, login})`, that returns a report or `null`.

   - It is for one program or project that has its own way to know.
   - When it answers, that is the result, even if stale.
   - When it fails, `usage` fails with its error.
   - `account` is the name asked for (`null` for a resolution without one) and `login` its login (`null` when there is none).

2. **A published report**, for every tool on the machine: `<state>/usage/<login key>.json` (B1). [SPEC.md,
   7](../SPEC.md#7-the-formats) has the format.

   - It is keyed by login, not by account name, so it stays right when a directory logs in as someone else and when two
     directories hold one login.
   - Without a login there is no published report.

3. **Claude Code's cache**, `cachedUsageUtilization` in the global config, with `source` `claude-code`. This needs no provider.

Between 2 and 3 the published report is used, unless the cache is fresh and the report is either stale or older than the cache.

- A report that is not an object, has another `version`, `accountUuid` or `organizationUuid`, or lacks a non-empty `source` or a
  readable `fetchedAt` counts as absent, as does such an answer from 1.
- In `windows` and `limits`, values that are not objects are left out, as are rows of `limits` without a non-empty string `kind`,
  and fields of the wrong type (and an empty `scopeKey`) are `null`.
- A `limits` that is absent or not a list is `[]`.
- `fetchedAt` in the result is UTC with exactly three fractional digits (finer digits dropped).

#### Publishing a report

`publishUsage(login, report)` writes source 2 and returns its path.

- It creates `<state>/usage/` (B1's rules) and replaces the whole file by a temporary sibling and a rename (A3 steps 3 and 4, no
  lock: the last writer wins).
- An argument that is not a known login, an empty `source`, a `fetchedAt` or `resetsAt` that is not RFC 3339, a negative
  `utilization` or `percent`, or an empty `kind` or `scopeKey` is `INVALID_ENTRY` and nothing is written.
- A `kind` this spec does not know is accepted.
- A provider that also wants limits recorded calls `markLimited` (B5) itself, for example with `limitFromUsage`.

#### Claude Code's cache

Claude Code writes its cache as `{fetchedAtMs, accountUuid?, utilization: {five_hour: {utilization, resets_at}, seven_day: ...,
seven_day_opus: ..., limits: [{kind, percent, resets_at, scope, scope_key}]}}`.

- For source 3, `data` is that object verbatim (it is `null` for the others), `fetchedAt` is its `fetchedAtMs` (`null` if absent)
  and `windows` comes from `data.utilization` (`{}` without one).
- `limits` comes from `data.utilization.limits`, leaving out rows whose `scope.surface` is not `null`: those limit one surface and
  not the account.
- Claude Code rounds its percentages up, so 99.1 is shown as 100 while the account still works.
- `utilization_precise` and `percent_precise` are therefore used when they are numbers.
- It is also `stale` when its `accountUuid` differs from the global config's `oauthAccount.accountUuid` (both absent counts as
  equal).
- That is Claude Code's own rule for ignoring the cache.
- Claude Code writes it at most once a minute and only when it fetches usage, so it can lag a live session.
- The cache belongs to a directory, so without a published report two directories with one login can show different numbers.

### What a status line gives

A status line MUST give `login`, `identity` and `usage` the account of [`accountOfHook`](#the-account-of-a-hook) in place of a name (B1), because
for `CLAUDE_CONFIG_DIR=$HOME/.claude` Claude Code uses `~/.claude/.claude.json` and the name `default` would read
`~/.claude.json`.

### Credentials

`credentials(name)` reads `<config home>/.credentials.json` only (never a keychain) and returns `{source: "file", path,
accessToken, expiresAt, expired, scopes, subscriptionType, rateLimitTier}` from the `claudeAiOauth` object.

- **The refresh token is never returned.**
- `expiresAt` is RFC 3339 UTC with three fractional digits (`null` if the file has none), and `expired` is `expiresAt <= now` with
  the caller's clock (`false` when there is no expiry); it reports an expired token rather than failing.
- It returns `null` when the file is absent, unparseable, a link (Claude Code opens it with `O_NOFOLLOW`), or has no
  `claudeAiOauth` object with a non-empty string `accessToken`.
- **Tools MUST NOT refresh tokens:** the refresh token rotates, and a refresh outside Claude Code logs Claude Code out.
- To get a fresh token, run `claude` (for example `claude auth status`) under that account.

## B3. Live sessions

*Provisional*

`liveSessions(name)` reads `<config home>/sessions/<pid>.json`.

- Only canonical file names count: `^[1-9][0-9]{0,9}\.json$` with ASCII digits (so `String(pid)` equals the stem; `0123.json` and
  non-ASCII digits are ignored).
- A file that is not a JSON object is skipped.
- Each record yields `{pid, sessionId, status}` sorted by `pid`, where `pid` comes from the file name and `sessionId` from the
  record (`null` if absent).

`liveSessions(name, {records: true})` also gives each entry `record`: the parsed object as Claude Code wrote it.

- Its fields are Claude Code's and may change or be missing.
- It is left out otherwise, and it is not for passing on unread, since it says what somebody works on and where.
- Whether numbers beyond 2^53 are kept exactly depends on the library.

### Status

`status` is decided as follows.

- If the record has a `pidDomain` that differs from the caller's, it is `unknown`; a record without `pidDomain` is in the caller's
  domain.
- Otherwise, if the pid definitely does not exist (`kill(pid, 0)` gives `ESRCH`, or the platform's equivalent), it is `dead`.
- If the lookup of the process itself fails (an error, a timeout, a missing tool, as opposed to a definite "no such process"), it
  is `unknown`, never `dead`: Claude Code treats an unreadable current start marker as the same process.
- If the process exists, the record's start marker is compared with the process's: `procStartFt` if the record has one (Windows),
  else `procStart`; equal is `live`, different is `dead` (the pid was reused).
- A record with neither marker whose pid exists cannot be proved dead and is `unknown`.
- `unknown` is never dead.

The caller's `pidDomain` and the process start marker MUST be computed exactly as Claude Code computes them, byte for byte:

- `pidDomain`: on Linux and WSL `linux:<trim(/etc/machine-id)>:<readlink(/proc/self/ns/pid)>`, for example
  `linux:11111111111111111111111111111111:pid:[1234567890]`. A part that cannot be read is the empty string, never a substitute:
  without a machine id the domain is `linux::pid:[1234567890]`, and with neither it is `linux::`. On Windows `linux:<lower-cased
  host name>`; on any other platform (macOS) the literal `linux`.
- `procStart`: on Linux the string of field 22 (`starttime`) of `/proc/<pid>/stat`, parsed after the last `)` because the command
  name may contain spaces and parentheses; elsewhere the trimmed output of `ps -o lstart= -p <pid>` run with `LC_ALL=C` and
  `TZ=UTC` (spacing inside the string is kept exactly). On Windows the record carries `procStartFt` instead (the process creation
  time as a FILETIME string).

Using the host name as the domain is wrong: every record Claude Code writes would be `unknown`. The process table and the caller's
domain are inputs behind an interface so conformance can fake them.

### Before something is changed

Before `handoverSession`, `moveSession`, `adopt`, `activate` change something, what cannot be looked at is not taken for no
session.

- When `sessions` cannot be listed for another reason than `ENOENT` or `ENOTDIR`, that is `IO_ERROR` (path: the directory), also
  with `force`.
- A record with a canonical name that is there and cannot be opened or read counts as `unknown`, and as one of the session that is
  asked for.
- The message names the file, since removing it is the way out.
- `force` and `exemptPids` work on it as usual.
- A record that is not a JSON object is skipped, as in `liveSessions`, and so are an entry that is not a regular file and a link
  that leads to nothing.

### The session of a process

`sessionOfPid(name, pid)` returns the `sessionId` that `sessions/<pid>.json` records, or `null` (no file, not a JSON object, no
non-empty string `sessionId`, or a pid below 1).

- Liveness is not checked; use `liveSessions` for that.
- Claude Code updates the record's `sessionId` when the conversation changes (`/clear`, resume) and deletes the file when it
  exits, so a launcher that knows its child's pid can follow the child's current conversation instead of guessing from transcript
  times.

### The account of a process

`accountOfProcess(pid, {logins})` says on which account a running Claude Code works. It always returns
`{account, sessionId, record, recordedIn, reason}`, and has no errors of its own.

- `account` is `null` when it cannot be told. `reason` then says why, and is `null` otherwise.
- `record` is the live record of the process, as `liveSessions` gives it with `records`, or `null`. `sessionId` is the one in it, `null` when there is
  none or it does not fit the grammar. It is what the process last wrote ([Limits of this](#limits-of-this)).
- `recordedIn` is the entry of `detect` with that record, only when `account` is `null`.
- With records in several accounts, `record`, `sessionId` and `recordedIn` are `null`, except that `record` and `sessionId` are given when `account` is and
  has one of them.

- **With the environment and a record it does not guess**: the two have to agree. Without the environment, the answer is
  the account in which the process was recorded, unless `~/.claude` is a link that leads elsewhere now. That can be wrong in the cases
  [below](#what-is-not-seen).
- With one account in `~/.claude` that is no link, it is `default` as soon as there is a record or the environment is known.
- There are two sources: the **record** `sessions/<pid>.json`, looked for in every account of `detect`, and on Linux the
  **environment** that the process was started with.
- A record counts only when its status is `live` ([Status](#status)). So one of an older process with the same number, of another
  pid domain, or without a start marker is no record here, and neither is one that cannot be read.

The first row that matches decides:

| `reason` | When |
|---|---|
| `no_process` | `pid` is below 1, there is no such process, or another one has the number when all was looked at |
| `unreadable` | Looking for the process fails. Or its environment is known and the `state` ([above](#gone-or-not-to-be-read-now)) of `current` in it is `unreadable`. Or `settings.json` of that `current`, or of the account with the only record, is there, or may be, and cannot be read |
| `other_environment` | Its `HOME` is empty or another directory than that of the caller. Or its environment is not known, and its only records are of another pid domain |
| `no_account` | Its environment is known, and `current` in it is `null` or `gone` |
| `redirected` | The settings of that `current`, or of the account with the only record, [send its sessions elsewhere](#an-account-that-sends-its-sessions-elsewhere) |
| `several_records` | There are records in several accounts, and either the environment is not known, or none is in the account of `current`, or the process **uses `~/.claude` as a link** |
| `switched` | The environment is known, and the only record is in another account than `current` |
| `not_certain` | The environment is not known, `~/.claude` is a link, and the only record is in another account than the one that it leads to |
| `no_record` | There is no record, and the environment is not known or the process uses `~/.claude` as a link. Try again for a second or two, and then stop: some processes never write one |
| `null` | Else. `account` is `current` of `detect` in the environment of the process when that is known, and otherwise the entry of `detect` with the record |

- The settings are looked at with `logins: false` too. A `settings.json` that Claude Code does not use (A4) changes nothing.
- `switched` is what a user can be told: it began on `recordedIn`, and `~/.claude` leads to another account now. `not_certain` is weaker: on macOS and
  Windows a session that was simply started on another account looks the same.
- An empty `HOME` counts as another one, since it is not known what Claude Code takes then. Without any `HOME`, the environment is not used.

More about it:

- The environment is not known on other systems than Linux, and when it cannot be read, has no `HOME`, or has a variable twice
  with two values. Neither is that of a process that sees other files than the caller, since its paths mean something else: one in
  another mount or pid namespace, such as a container, and one with another root directory (`chroot`). For the last, `/proc/<pid>/root` is
  compared with `/proc/self/root`, both the text of the link and the device and inode of what it leads to. When one of these
  cannot be read, the environment is not known.
- `detect` in that environment is `detect` with all variables of the process and the home directory of the caller.
- **`overriddenBy` is about the process as it runs**, not about a new start, when the environment is known. So it has an API key that
  only the process has. It also has `CLAUDE_SECURESTORAGE_CONFIG_DIR` when the process has that variable and it leads to another directory
  than `configDir` (by `configDirKey`, A2), since the credentials are then those of the other one.
  - An empty value means `~/.claude`. One that is not absolute, only blanks included, is always another directory.
  - When the settings of the account have the variable, only they count, as everywhere (A4).
  - Its place in the list is that of A4.
  - Without the environment, `overriddenBy` is that of `detect` for the caller, and nothing shows what the process has.
- It "uses `~/.claude` as a link" when that entry is a link and the path goes over it: `CLAUDE_CONFIG_DIR` is not set, or its
  value leads over that entry, however it is spelled.
- **Why there is no account after a switch.** A Claude Code that was started as plain `claude` follows `~/.claude` with its next message, and
  so do its transcript and its login, but its record stays where it was
  ([measured](BACKGROUND.md#a-switch-under-a-running-session)). Part of the conversation is in one account and part in the
  other. A tool that needs an answer asks the user.
- Any pid is taken. For a program that is no Claude Code, the answer is the account that Claude Code would use in its environment.
  With a `sessionId` it is a Claude Code.
- The start marker is read once more at the end, and when it has changed, another process has the number.

#### What is not seen

**Without the environment, and with `~/.claude` as a link, only sessions on the account that it leads to now give an answer.** For every other
account it is `not_certain`, also for a process that was started on the directory of that account and never used `~/.claude`: nothing shows how it was
started. On macOS and Windows that is the daily case for somebody who switches `~/.claude` between accounts.

Without the environment the answer is the account of the record in these cases too, though the process works on another one:

- `~/.claude` was a link when the process started, and is a directory again.
- `~/.claude` was a link and is not there, also for the moment in which a tool replaces it.
- The process was started with `CLAUDE_CONFIG_DIR` set to a link such as `~/.claude-work`, and that link leads to another directory now.
- The settings of another account send its sessions to the account with the record, and the process was started on that other one. Its login
  and global config are not those of the answer.

With the environment but without a record, the answer is the account to which the path in it leads now. When a link on that path, other than
`~/.claude`, was changed since the start, or `~/.claude` was a link and is a directory again, earlier messages can be in another account.

With or without the environment, the settings of a project and managed settings are not looked at. They can set `CLAUDE_CONFIG_DIR` and
replace the login too.

### The account of a hook

`accountOfHook(payload, {logins})` says on which account the session runs that called this program as a hook or a status line. `payload` is the
parsed JSON that Claude Code gives on standard input. It always returns `{account, reason}`, and has no errors of its own.

- **`current` of `detect` is not enough there:** Claude Code can take `CLAUDE_CONFIG_DIR` out of the environment of its children, and does so with
  `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`. `transcript_path` still says it, since it is the config directory
  [as it was given](BACKGROUND.md#hooks-the-status-line-and-who-a-session-belongs-to).
- `account` has `state`, which is `ok` unless there was no path. When it is `null`, `reason` says why. A program then records nothing about an account, and shows
  no account or says that it is not known.
- Only `transcript_path` and `session_id` of the payload are looked at. The file need not be there yet.

"The variable" is `CLAUDE_CONFIG_DIR` of the caller when it is not empty. The first row that matches decides:

| `reason` | When |
|---|---|
| `no_account` | `transcript_path` is absent, `null` or empty, and there is no `current` |
| `unknown_path` | `payload` is no object. Or the path is there and is no string or not absolute, `accountOfFile` gives no account for it, or one whose `state` is not `ok`. A hook in WSL gets a path of Windows, for example |
| `disagree` | There is a path, and the variable names another account, or none that is there and can be looked into. An account with the same `projectsDir` is no other one: the answer is then that of the variable |
| `several_accounts` | There is a path and no variable, the path as it is written is inside no account, and several accounts have the `projectsDir` that it is in |
| `switched` | The live records of the session are in other accounts only: `~/.claude`, or another link that its directory was given by, leads to this one since |
| `redirected` | The settings of the account [send its sessions elsewhere](#an-account-that-sends-its-sessions-elsewhere). Or those of another account in `detect` send them here, and this directory has no global config of its own |
| `null` | Else |

**Which account it is**

- `current` when there is no path, when the variable is set, and when the path leads to the directory of `current` and either goes over `~/.claude` or that is no link.
  So it has the login that this Claude Code uses, also where one directory has two.
- Else what `accountAt` gives for the directory that `accountOfFile` finds.

**The live records** are those of `CLAUDE_PID` in the environment of the caller when that is a pid, else those with the `session_id` of the payload, in the accounts
of `detect` and in the one that was found. When there are none, nothing is known of a switch. **Why `switched` is no answer:** the payload can still have the limits of the account before, and
they would be recorded for the wrong one.

**`overriddenBy`** is as in [`accountOfProcess`](#the-account-of-a-process) with the environment of the caller, so with `CLAUDE_SECURESTORAGE_CONFIG_DIR`.
It is `null`, which means not known, with `logins: false`, and when that environment is not the one of the session:

- there is a path and no variable, and the account is not the one of plain `claude` by the rule above. So the variable was taken out, and
  keys may have been too;
- `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` is set and not empty.

A program MUST NOT record a limit unless `overriddenBy` is an empty list ([B5](#b5-availability-state)).

**What is not seen.** In the first three, a payload can have the limits of somebody else, and they are recorded for the account of the answer:

- A link that was switched away **and back**, with an answer in between: until the next answer the payload has the limits of the other account, and the record is in
  this one.
- Somebody signs in to another login in the same directory. That an open session keeps showing the old limits then is assumed from the switch, and was not
  measured.
- A switch, when the directory from before has no other name, so that `detect` does not list it.
- A switch after `/clear`, without `CLAUDE_PID`, which older versions do not give, since the record keeps the old session id. A session that has no record is
  never `switched`.
- An account that is mounted at a second place (a bind mount): a path there is `unknown_path`.

### Limits of this

Claude Code does not register every process: teammate agents, some child sessions and parked spare processes write no record, and
a gated storage backend may keep records outside `sessions/`.

After a switch of `~/.claude`, the record of a Claude Code that was started as plain `claude` stays in the account that was there.
It is not written again while `~/.claude` leads elsewhere, also when the conversation changes, and it is left behind when Claude Code
exits. So the session is not `live` in the account that it now writes to, and the `sessionId` in the record can be an old one.

So B3 is best effort: it can prove that a session is live, not that none is.

## B4. Session handover

*Provisional*

`handoverSession(id, from, to, {overwrite, force, fastForward})` copies a conversation so `claude --resume <id>` works under
another account.

- Copy, never move.
- Checks run in this order.

### The checks

1. `id` MUST match `^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$` (Claude Code ids are UUIDs), else `INVALID_SESSION_ID`.

   - The grammar excludes `.` and separators, so an id cannot climb out of the account.
   - As defence in depth every location computed from it MUST also stay inside the config home after normalisation, and locations
     are deduplicated before use.

2. The account gate for `from`, then `to`.

3. `from` and `to` that are the same account (the same name, or an alias group, B7's `default` and slot account included) are
   `SAME_ACCOUNT`; otherwise `overwrite` would delete the source.

4. The locations are `projects/<slug>/<id>.jsonl`, `projects/<slug>/<id>/` (`subagents/`, `tool-results/`), `file-history/<id>/`,
   `session-env/<id>/` and `tasks/<id>/`, those that exist by `lstat`.

   - Their parent directories (`projects`, `projects/<slug>`, `file-history`, `session-env`, `tasks`) must be real directories by
     `lstat`: this library does not move sessions through links, so a parent that is a link (or any other non-directory) is never
     a session location.
   - This is a rule of this library, since another account may use what is behind the link.
   - Claude Code itself reads and writes transcripts through a linked `projects` or project folder.
   - Nothing under it is read from the source, and a source parent that is a link has its relative path listed in `skipped`.
   - Nothing is ever written through a link in the destination (step 6).
   - The source slugs are the real directories under `projects/` of `from`.
   - Then `<id>.jsonl` as a regular file is looked for behind the links: a linked `projects`, and linked folders in it.
   - It is `SOURCE_BLOCKED` when one there is newer (`mtime`, in milliseconds) than each one in the real folders and is not the
     same file (device and inode) as one of them, or when the real folders have none.
   - Taking the older copy would lose what came after it.
   - A link to a real folder of the same account is no reason, and neither is an older copy.
   - The path is the link, and of several folders the first bytewise for which this holds.
   - The message says that the session is reached through this link and that sessions are not moved through links.
   - When the same file is reached in `to` under the same folder name, it says instead that `to` already has the session, so that
     nothing needs to be moved.
   - So does the message of `DESTINATION_BLOCKED` (6) when only `to` has the link.
   - When the real folders have none and what is behind a link cannot be looked at, it is `IO_ERROR` (path: what could not be
     looked at; the message names the link), since the session may be there.
   - A link that has the session goes before that, and a link that leads nowhere has nothing.
   - Otherwise, if no source location is a regular file or a directory: `SESSION_NOT_FOUND`.

5. `SESSION_LIVE` while B3 reports a session with this id in `from` as `live`, or as `unknown` unless `force` is set, since the
   copy would be torn.

   - `force` overrides `unknown` only, never `live`.
   - The message says which of the two it was.

6. `DESTINATION_BLOCKED` (path: the offending destination parent) if a source location needs a parent in `to` (`projects`,
   `projects/<slug>`, `file-history`, `session-env` or `tasks`) that exists and is not a real directory.

   - Nothing can be written there, and a handover that returns success with the transcript missing would make `claude --resume`
     fail, so it is an error, whether or not `overwrite` is set.
   - A destination parent that is a link and has no source location to receive is ignored.
   - Each parent is looked at once more (`lstat`) after it was found or made for the copy, before anything is written below it,
     with the same error.

7. `SESSION_EXISTS` if any location of the id exists in `to` (a link at the location counts), unless `overwrite`.

   - The check covers the five location kinds under the union of the real (non-link) project slugs of `from` and of `to`, so the
     same id under another project in `to` counts, and `overwrite` removes all of those.
   - Locations under a linked parent in `to` are not checked or removed.

### What cannot be looked at

Right after `SAME_ACCOUNT`, `from` is looked at first and then `to`.

- `projects`, `file-history`, `session-env`, `tasks`, a folder under `projects` itself, and the locations of the id in the last
  three must be there or be missing (A3).
- So must the list of `projects`.
- A project folder in which `<id>.jsonl` or `<id>` cannot be looked at is passed over, and one in `from` is listed in `skipped`.
- It is `IO_ERROR` (path: `<id>.jsonl` in that folder) only when it matters:
  - it is in `from`, and no other project folder there has the transcript: the session may be in it;
  - it is in `from`, and `to` has a location of the id under the same folder name, which would be deleted without being compared;
  - it is in `to`, and `from` has a location under the same folder name, which would be written there.

A folder that is closed in both is only passed over.

- The first of these is decided before `to` is looked at, and folders are taken in bytewise order.
- Before old locations in `to` are replaced or removed, every directory in them must be listable, else it is `IO_ERROR` (path:
  that directory) with nothing changed: it could not be removed afterwards.
- All this holds for `handoverSession`, `planMove` and `moveSession`.
- Operations that only read are lenient: `locateSession`, `sessionsFor`, `sessionsForAll` and `ancestors` pass over what they
  cannot look at, and `allSessions` names it in `unread`.

### One folder under two names

On a case-insensitive filesystem `projects/-Dev` in `from` and `projects/-dev` in `to` are one folder.

- Taking them for two would delete the new copy as an old one.
- So names are not compared as texts alone.
- For each project folder of `from` that has a location of the id or is closed, and whose name is not in the list of `projects` in
  `to` byte for byte, `lstat` that name in `to`.
- When it is there and is the same entry (device and inode) as a listed one, that entry goes by the name that `from` has, in every
  rule of this section: locations, linked parents, the pairs of `fastForward`, closed folders and the paths of errors.
- The folder on disk keeps its spelling.
- When two folders of `from` that both have a location of the id are one entry in `to`, it is `DESTINATION_BLOCKED` (path: the
  second of them, bytewise, in `to`), since it cannot hold both.
- This is decided after the rules for what cannot be looked at, also in `planMove`.
- When neither was there, it shows only when their directories are made: a directory that is the same entry as that of another
  project folder is the same error, before anything is replaced.

### The copy

The copy takes regular files and directories only, decided by `lstat`.

- Links, FIFOs and devices are never followed or copied; they are listed in `skipped`, as are linked parent directories (4).
- File modes are kept, new directories are 0700, and `from` is never touched.
- The result is `{copied, skipped}`: relative paths from the config home, `/` separated, sorted bytewise, `copied` listing files
  only.
- Source files are read with `O_NOFOLLOW` and `O_NONBLOCK` so a swapped-in link or FIFO cannot redirect or hang the copy.

### The swap

A failure must not lose data, so an old location is never removed before the new ones are in place:

1. Every copy is built next to its destination location as `<location>.tmp.<suffix>`.
2. Every old location in `to` that has to go is renamed to `<location>.old.<suffix>`. One that is a link is renamed itself, never
   followed. Transcripts are renamed last. With `fastForward`, each `.old.` transcript of a pair is then compared once more, with
   the finished `.tmp.` copy. When it is no longer a prefix, somebody has added to it since: the renames are undone and it is
   `SESSION_DIVERGED` (path: the location). A read that fails is `IO_ERROR` (same path), after the same undoing. `overwrite`
   compares nothing.
3. The copies are renamed to their locations, transcripts first. A location that is there by now was made in the meantime: the
   renames are undone and it is `SESSION_EXISTS`.
4. The `.old.` ones are removed. With `fastForward`, each `.old.` transcript of a pair is compared once more right before that,
   with the transcript that is now at the location. When it is no longer a prefix, or one of them cannot be read, it stays and its
   path is in `kept`. A failure to remove is not an error: they are out of the way.

`<suffix>` is `<pid>.<12 random hex>` as in A3. A failed copy (an unreadable file, for example) or a rename that fails in 2 or 3
is `IO_ERROR` (path: what could not be read or renamed). All renames are undone in reverse order, and the temporary files and the
directories that were made are removed, so `to` is as it was.

Undoing never replaces anything: before each rename back, `lstat` the place it goes to, and when something is there, or it cannot
be looked at, do not rename.

- An old copy that is not renamed back for this reason, or because the rename fails, makes the error `IO_ERROR`, whatever started
  the undoing.
- Its path is the `.old.` path that holds it (the first, when there are more), and the message names every such path.

When the process ends in the middle, `from` still has the session, and `to` can hold `.tmp.` and `.old.` entries.

- By the order of the renames, `to` then has a transcript of the session or nothing of it, so a move, and a handover with
  `fastForward` or `overwrite`, can be done again.
- **Do that before going on with the session in `to`, and before deleting any of these entries**: until then an `.old.` entry can
  be the only place in `to` with a part of the old copy.
- The user may delete them after that, when no handover is running.
- Neither name is a location of the session, since an id has no `.` and a transcript ends in `.jsonl`: no operation finds, copies
  or removes them.

### What `kept` says

`kept` is a field of the result only when it is not empty: the full paths of the `.old.` transcripts that were kept on purpose in
step 4, sorted bytewise.

- They may hold lines that the session in `to` lacks, because somebody added to the old copy during the handover.
- A tool tells the user where they are, and that they can be deleted once the user has seen that nothing in them is missed.
- An `.old.` entry that only could not be removed is not in `kept`: nothing in it was to be saved.
- `skipped` is about `from`.

### What somebody else writes meanwhile

What somebody else writes to `to` meanwhile is kept, except in these moments, which cannot be closed with a file system alone:

- Between the last `lstat` of a location and the rename to it. A file that is made then is replaced.
- Between the last comparison of an `.old.` transcript and its removal. A line that is written then, through a file that was open
  already, is lost.
- Between the `lstat` of a parent and the use of it. A link that takes its place then is written through.
- With `overwrite` nothing is compared, so all that is added to the old copy before it is removed goes with it. The same holds for
  files other than transcripts with `fastForward`.

`fastForward` refuses a session that is live in `to`, and `overwrite` does not look.

A caller that uses `overwrite` makes sure that nothing runs on the old copy.

After a successful copy the two transcripts diverge; neither is updated from the other.

### Fast-forward

`handoverSession` also takes `fastForward`, off by default, for moving a session back to an account that still holds an older copy
of it.

- With `fastForward` (and without `overwrite`), step 7 changes.
- For each source slug whose `projects/<slug>/<id>.jsonl` is a regular file in both `from` and `to`: if every such destination
  transcript is a byte prefix of the source transcript (equal content counts), the handover goes on and replaces every location of
  the id in `to` exactly as `overwrite` does; if any is not, it fails with `SESSION_DIVERGED` (path: the first such destination
  transcript, by slug bytewise).
- When no source slug has a destination transcript, step 7 applies unchanged, so other locations of the id in `to` are still
  `SESSION_EXISTS`.
- `overwrite` takes precedence: with both set, nothing is compared.
- With `fastForward` the target's copy is about to be replaced, so two more checks come right after step 5: `SESSION_LIVE` while
  B3 reports a session with this id in `to` as `live`, or as `unknown` unless `force` is set; and `SESSION_EXISTS` when `to` holds
  the id's transcript under a slug where `from` has none, since that copy would be deleted without being compared.

### Project slug

`projectSlug(cwd)` is Claude Code's folder name for a working directory under `projects/`: every UTF-16 code unit of `cwd` outside
`[a-zA-Z0-9]` becomes `-` (so an astral character gives two hyphens), and when the result is longer than 200 characters it is cut
to 200 and followed by `-` and the base 36 text of `abs(h)`, where `h` is a signed 32-bit hash of the original `cwd` (`h = (h * 31
+ codeUnit) mod 2^32` over its UTF-16 code units, starting at 0, read as signed).

- The string is used exactly as given: no normalisation.
- (With `CLAUDE_CONFIG_DIR` set, `CLAUDE_CODE_PROJECT_DIR_NAME` replaces the folder name for that session; `projectSlug` does not
  look at it, and operations that search every project folder find such a session anyway.)

### Sessions of a project

`sessionsFor(name, cwd)` lists the session ids of that project in an account, newest first: the regular files (by `lstat`) named
`<id>.jsonl` directly in the project folder whose `<id>` fits the session id grammar, as `[{id, mtime}]` with `mtime` as RFC 3339
UTC with three fractional digits, ties broken by id bytewise.

- The folder is `projects/<projectSlug(configDirKey(cwd))>/`. Claude Code names it after the real path of the directory it is
  started in, so a `cwd` that leads through a link finds the sessions too. The directory can be gone (A2, keys).
- A `cwd` that is not absolute, the empty one included, is `INVALID_ENTRY` (path: the value as given). This is checked first,
  before the account.
- `projects` and the project folder can be links to directories, which Claude Code follows. A transcript that is a link is not
  listed. When there is no such folder, or it cannot be read, the list is empty.
- For a directory that was moved and left a link behind, the sessions from before the move are under the folder name of the old
  path. Claude Code looks under the new one, and so does this. `allSessions` has them.

### Finding a session to go on with

`findSession(id, {lastOn, on, logins})` says where a session is and which account goes on with it. It returns
`{id, account, session, status, others, unread}`, or `null` when no account has it.

- `id` is a session id, or `<account>:<session id>` (A6). The one in the result is the session id alone.
- `account` is an object of `detect` (A2), so its `launchEnv` starts it. With `logins: false`, `login` and `overriddenBy` are
  `null` and not read.
- `session` is the entry of `locateSession` for the newest transcript in that account. `owner` and `orgsSeen` are `null`, which means not
  read.
- **`session.cwd` is where `claude --resume` must run.** It is the `cwd` that `locateSession` gives, by the same rule.
  - The transcript is read in pieces, and no further than the line that has it. There is no limit: when no line has it, all of it is
    read.
  - `null` means that no line has it, or that the transcript cannot be read. That is no error here.
  - The directory need not exist any more. Claude Code does not find the session from another one, so a program says so and does not start it
    elsewhere.
- **`status` says whether the session runs**, in `account` or in any account of `others`. Look at this one and not only at that of `session`: a
  session that was started before `~/.claude` was switched has its newest transcript in one account and its record in the other
  ([measured](BACKGROUND.md#a-switch-under-a-running-session)). The first that matches:
  - `live` when the `status` of one of these entries is `live`;
  - `unknown` when that of one is `unknown`, or when `sessions` of one of these accounts cannot be listed or a record in it cannot be read, by the
    rules of [B3](#before-something-is-changed). The `status` in the entry passes over that, as in `locateSession`;
  - `dead` when that of one is `dead`, else `none`.

  An account without a copy is not looked at, and nothing is known of those in `unread`.
- `others` has `{account, session}` for each other account with a copy, in the order in which they would be taken. No transcript of these is
  opened, so `cwd` is `null` too, and means not read. For one that the user picks, `locateSession(id, [account])` gives it.
- `unread` has the paths that may hold a copy and were not looked into, as `{path, code}`, sorted bytewise by path, each once.

```
found = findSession(id, {lastOn: stored.configDir})
if found is null: say that no account has it
if found.status is live or unknown: ask, since it is running, or may be
if found.session.cwd is null or no directory: say so, and do not start it
orgs = organizationsOf(found.session, found.account)
if orgs.ask: ask, with the names in orgs.from and orgs.to
run "claude" with orgs.resume.args in orgs.resume.cwd with applyEnv(env, found.account.launchEnv)
```

To go on with it on another account, `organizationsOf` ([B8](#the-organizations-of-a-conversation)) for that account says whether to ask first, and
`moveSession` takes it there.

**After a move, a start needs `--allow-account-switch`.** The transcript names the old login as its `owner`, and Claude Code then refuses a plain
`--resume`. It changes nothing when it refuses. The `owner` can stay the old one after messages on the new account too
([measured](BACKGROUND.md#hooks-the-status-line-and-who-a-session-belongs-to)), so this does not end with the first of them. So start with the
`resume.args` of `moveSession`, and later with those of `organizationsOf`, which have the flag when it is needed.

**That is so with `--print`. An interactive Claude Code asks the user itself**, whatever the arguments, and then goes on in a copy
with a new session id ([measured](BACKGROUND.md#21357)). So:

- A program that starts it in the user's terminal passes the same arguments. The user answers, and the id that was moved is not the one that goes on.
- A program that types into an interactive Claude Code by itself must not take this question for the input box, and must not answer it for the user.
  It stops, and tells the user to resume the session once by hand and to use the id of the copy from then on.

**For an id alone**, the first of these that has the session:

1. The account of `lastOn`, the `configDir` that the program stored when the session last ran.
2. The one with the newest transcript, by `mtime` in milliseconds.
3. Of equally new ones: that of `current` of `detect`, then that of `default`, then in the order of `locateSession`.

What `lastOn` leads to is found as by `accountAt`:

| `lastOn` | |
|---|---|
| Is `null`, empty or not given | Not known |
| Is not absolute | `INVALID_ENTRY` |
| `unreadable` ([A2](#gone-or-not-to-be-read-now)) | `ACCOUNT_UNAVAILABLE` (path: its `configDir`). The copies that can be read may be older |
| `gone` | Passed over |
| Goes over the entry `~/.claude` while that is a link, and the account is managed or has a path that does not | Passed over. The link can lead to another account than it did when the path was stored |
| Is an account whose settings [send its sessions elsewhere](#accounts-that-send-their-sessions-elsewhere) | `CONFIG_DIR_REDIRECTED` (path: its `settings.json`), whether it has a copy or not |
| Has the session | It is taken, also when another copy is newer. `others` shows that one |
| Does not have it, and something in it cannot be read | `ACCOUNT_UNAVAILABLE` (path: that) |
| Does not have it | Passed over |

- The directory of `lastOn` need not be one that `detect` lists.
- **A date says when a file was written, not what is in it.** A copy that somebody made by hand can have a newer date and older
  content. And when `~/.claude` was switched under a running session, two accounts have a part each, and the newer one only has what was
  said after the switch ([measured](BACKGROUND.md#a-switch-under-a-running-session)). Nothing shows that but `others`, so a program
  that knows `lastOn` should give it, and one that has a user to ask can show `others`.

**With an account in front, or in `on`,** that account is binding, and the others only appear in `others`. `lastOn` decides nothing then, and nothing is read
there. One that is not absolute is `INVALID_ENTRY` all the same.

- `on` is a reference or an account object ([B1](#accounts-as-arguments)). An empty reference is as not given. No account at all, such as a `current` that is
  `null`, is `ACCOUNT_NOT_FOUND`. An account in front and `on` together are `INVALID_ENTRY`, also when `on` is no account.
- A reference has to pass the account gate, and need not be one that is listed. A login means the account that has the session.
- An account object whose `configDir` is not absolute is `INVALID_ENTRY`.
- For an account object, its directory is looked at as that of `lastOn`: `unreadable` is `ACCOUNT_UNAVAILABLE` (path: its `configDir`), and `gone` is
  `SESSION_NOT_FOUND`.
- `REFERENCE_AMBIGUOUS` when several accounts with that login have it.
- When it does not have the session, the first that matches:
  - `CONFIG_DIR_REDIRECTED` (path: its `settings.json`) when its settings
    [send its sessions elsewhere](#accounts-that-send-their-sessions-elsewhere). A copy that is there all the same does not count;
  - `IO_ERROR` when something in it cannot be read. The path is the first one in it, bytewise;
  - `SESSION_NOT_FOUND`.
- A login can mean several accounts. When one of them has the session, that is the answer, also when another one cannot be read or sends its
  sessions elsewhere: that is then in `unread`. When none has it, each row above is about any of them, and the path is that of the first
  such account, in the order of `accounts` of `detect`.

**What was not looked into.** A path is in `unread` with the first `code` that fits:

| `code` | The path |
|---|---|
| `ACCOUNT_UNAVAILABLE` | The `configDir` of an entry in `unavailable` of `detect` |
| `CONFIG_DIR_MISSING` | That of the warning. A relative `CLAUDE_CONFIG_DIR` is given as it is written, since nobody knows where it leads |
| `LISTING_FAILED` | That of the warning |
| `IO_ERROR` | A `projects` that cannot be listed. A project folder in which the transcript cannot be looked for, or that was there, or had it, and could not be looked at a moment later. Or a link instead of one of these when its `state`, by the [rule of A2](#gone-or-not-to-be-read-now), is `unreadable` |
| `CONFIG_DIR_REDIRECTED` | The `settings.json` of an account that sends its sessions to a directory that is not looked in ([below](#accounts-that-send-their-sessions-elsewhere)) |

A directory, or a link in its place, that is `gone` by that rule is not in it, since nothing is there. So a link that is left of a
deleted account does no harm, and neither does a link to a file. A link through a file (`/data/file/sub`) is not `gone`. When no account
has the session and `unread` would not be empty, the result is not `null` but an error, since the session may be there: `IO_ERROR` (path: the first
with another code than `CONFIG_DIR_REDIRECTED`), and when there is none, `CONFIG_DIR_REDIRECTED` (path: the first).

Errors, in this order: `INVALID_SESSION_REF` for an `id` with a `:`, `INVALID_SESSION_ID` for another, `INVALID_ENTRY`, those of the
binding account or of `lastOn`, and the two for a session that was not found. A machine where Claude Code has not been used gives `null`.

`null` means that no account that `detect` lists has the session, nor that of `lastOn`. It can still be in a directory that is not listed, such as
`~/.claude-work copy`, whose name cannot be used (`NAME_NOT_USABLE`, A2).

As in `locateSession`, links to `projects` and to project folders are followed, and a folder that two accounts share counts for both.

#### Accounts that send their sessions elsewhere

An account with [`CONFIG_DIR_REDIRECTED`](#an-account-that-sends-its-sessions-elsewhere) is never the answer and never in `others`, since
`claude --resume` does not look there. A copy in it is from before the setting, and nothing in it is looked at. That holds
with `logins: false` too.

- As `lastOn`, in front, or in `on`, it is `CONFIG_DIR_REDIRECTED` (path: its `settings.json`, `target`: the value in it), wherever its settings lead.
- Else it is passed over, and `unread` has its `settings.json`. It has not when the settings name the directory of an account that is looked
  in anyway: one in `accounts` of `detect`, or that of `lastOn`, `on` or in front, that does not send its own sessions elsewhere. The two are compared
  as in `accountAt`, so by any path. A value that is not absolute, or is no string, names no such directory.
- An account whose `settings.json` cannot be read is looked in like any other: Claude Code runs as the same user and cannot read it either.

**With one account, whose `~/.claude/settings.json` has such a setting,** the sessions are in a directory that `detect` does not list. In a plain
shell `findSession` then finds no session at all, and says `CONFIG_DIR_REDIRECTED` for every id. This is the way on:

1. Call `findSession(id, {lastOn: target})` with the `target` of the error, when that is absolute. It gives `status` and `session.cwd`.
2. Start **the account with the settings** in that `cwd`, with its own `launchEnv`, and not the account that was found. Claude Code follows its settings and
   finds the session there ([measured](BACKGROUND.md#hooks-the-status-line-and-who-a-session-belongs-to)). The account of the directory itself would have
   another global config, and could go through the setup of Claude Code again. `organizationsOf` with the session that was found and the account with the
   settings gives `ask` and the `resume` to start it with.

### Locating a session

`locateSession(id, accounts, {scan})` finds a session in every account.

- `id` must match the session id grammar, else `INVALID_SESSION_ID`.
- Without `accounts`, the accounts searched are `accounts` of `detect` (A2): also managed homes without a name, directories like
  `~/.claude-clientA` and the directory this process runs on.
- Spec files are never read.
- With `accounts`, a list of references and account objects (B1), they are the ones that `selectAccounts` gives for the
  references, with its errors, and the objects as they are.
- A directory that is given twice is searched once, a reference before an object.
- These need no evidence: a session can be moved to an account that Claude Code has not run on yet.
- In each, every folder under `projects/` that holds `<id>.jsonl` as a regular file (by `lstat`) gives one entry.
- As in `sessionsFor`, `projects` and the folder can be links to directories, and a transcript that is a link is not found.
- A folder that two accounts share gives an entry for each of them, since each can resume the session.
- Within one account a folder that is reached twice (device and inode) gives one entry: under its own name before that of a link
  to it, else under the first name bytewise.
- `handoverSession`, `planMove` and `moveSession` do not go through such a link (step 4), and neither does `ancestors`.

An entry is

```
{account, home, configDir, slug, transcriptPath, mtime, cwd, status, owner, orgsSeen}
```

- `account`, `home` and `configDir` are `name`, `home` and `configDir` of the account object. `account` is `null` for a directory
  without a name, so `configDir` is what says where an entry is.
- `transcriptPath` is the full path through that `configDir`; `mtime` is formatted as in `sessionsFor`.
- `status` is B3's for this session id in that account: `live` if any record with this `sessionId` is live, else `unknown` if any
  is unknown, else `dead` if any is dead, else `none`.
- `cwd`, `owner` and `orgsSeen` come from one scan of the transcript.
  - The file is split on `\n`, and a last segment without a trailing `\n` is ignored (it may be half written).
  - A line longer than 65 536 bytes (counted before the `\n`, so a `\r` counts), not strict UTF-8 JSON, or not an object is
    skipped; one bad line never rejects the file.
  - A transcript that cannot be read is `IO_ERROR` (path: the transcript); an unreadable `projects` or slug folder is skipped, as
    in `sessionsFor`.
  - `cwd` is the value of the first top-level string `cwd` field, on any line, whose `projectSlug` equals the slug, else `null`;
    it is where `claude --resume` must run.
  - `owner` is the last line with `type` `session-owner`, as `{accountUuid, organizationUuid}` (each `null` when absent or not a
    string), or `null` when there is none.
  - `orgsSeen` lists the string `organizationUuid` values of lines with `type` `session-owner` or `credential_org`, without
    duplicates, in first-seen order: the organizations the conversation has been sent to.
- With `scan: false` (the default is `true`) no transcript is opened, and `cwd`, `owner` and `orgsSeen` are `null`, which means
  not read.
  - An empty `orgsSeen` would say that the conversation went to no organization.
  - `planMove` and `ancestors` need the content and always read it.

Entries are sorted by `mtime` newest first, then account name with `null` last, then `configDir`, then slug, bytewise.

- No match is an empty list, not an error, and so is a machine where Claude Code has not been used.
- A list does not say what could not be read: a closed `projects` looks like an empty one. `unread` of `findSession` does.
- Without accounts, and in `sessionsForAll`, a directory that `detect` lists and that cannot be listed (A2) is `IO_ERROR` (path:
  the directory), since a plain list cannot say that something is missing.

### Listing sessions

`sessionsForAll(cwd)` returns `sessionsFor(account, cwd)` for the same set of accounts as `locateSession` without `accounts`.

- `allSessions()` returns the sessions of every project in every account, as `{sessions, unread}`.
- Both give entries

```
{account, home, configDir, slug, id, transcriptPath, mtime}
```

with the fields of `locateSession`, sorted by `mtime` newest first, then account name with `null` last, then `configDir`, then
slug, then id, bytewise. No transcript is opened and no login is read.

- `allSessions` looks in every folder in `projects`, with the rules of `sessionsFor`. It looks at nothing below such a folder, so
  transcripts of subagents are not in it.
- A `projects` or a project folder that is reached twice, by device and inode, is listed once. The two are counted apart, since
  the `projects` of one account can be a project folder of another one. It is listed for the account of `current` when that is one
  of them, else for the first in the order of `accounts`. Within one account it is listed under its own name before that of a link
  to it, else under the first name bytewise. A copy of a session in two accounts is two files, and two entries.
- `unread` has the paths that may hold more, sorted bytewise, each once. When it is empty, everything that can hold sessions of an
  account was read. Two things are not in it: a transcript that is itself a link, which is never listed, and an account whose
  settings send its sessions to another directory. `detect` has the warning `CONFIG_DIR_REDIRECTED` for that one. In it are:
  - the paths of the warnings `LISTING_FAILED` and `CONFIG_DIR_MISSING` of `detect`, and the `configDir` of each entry in
    `unavailable`;
  - a `projects`, or an entry in it, that cannot be looked at, cannot be listed, or is a link that leads nowhere. One that is
    listed twice is named once, as above. A `projects` that is missing, and a file, are not in it;
  - a transcript that cannot be looked at, unless it is gone (`ENOENT`).
- `allSessions` has no error for a directory that cannot be read, since `unread` says it. A machine where Claude Code has not been
  used gives two empty lists.

An implementation whose file system calls are asynchronous looks at many transcripts at a time, and the result does not depend on
which answer comes first. A machine can have hundreds of thousands.

Claude Code handles the account change itself: on resume it appends a `credential_org` record for the new org. It may warn that
thinking blocks from another org cannot be reused; whether it does depends on the mode and model.

## B5. Availability state

*Provisional*

Whose limit it is, the file and the merge are in [SPEC.md, 7](../SPEC.md#7-the-formats). This section adds the operations.

### The limits file

- `<state>/limits/<login key>.json` (B1, B2) when the account has a login. The top level also carries `accountUuid` and
  `organizationUuid`; a file where either differs from the login is not understood.
- `.claude-code-multi-account-state.json` in the account dir when it has none. Entries in it do not apply once the account has a
  login.

An account whose own `settings.json` replaces the login (an `env` block or `apiKeyHelper`, A1) counts as having none here: what it
runs into is not the login's limit.

- So a limit that a session met there is recorded, with `markLimited`, and goes to the file in the account dir. What `usage` says
  of the login is no limit of such an account, and a tool MUST NOT record it there.
- A variable in the environment of the session can replace the login too. A tool MUST NOT record a limit that a session met then,
  in either file. This goes first when both are so.
- `markLimited` does not check that, since only the caller knows whether the `claude` it speaks of runs with such a variable.
  `overriddenBy` names what replaces the login but not whether a variable or `settings.json` does, so the caller looks in the
  environment of the session.
- `overriddenBy` describes a start with `launchEnv`, also in `current` of `detect`. A session that was started with
  `CLAUDE_SECURESTORAGE_CONFIG_DIR` in its environment uses the login of that directory, and nothing in `current` says so. The
  caller looks for that variable too. `accountOfProcess` and `accountOfHook` (B3) do say so, when they know the environment of the session.

"Has no login" means that the global config is missing or names none.

- When it is there but is not a readable UTF-8 JSON object, who is signed in is not known, and `markLimited` and `clearLimited`
  fail with `STATE_FILE_INVALID` and the path of the global config: an entry in the wrong file would be lost without a word.
- Reads use the file in the account dir then.

Every function here takes an account name and finds the file through it, so a caller never handles ids.

- The login is read once per call.
- A program that runs inside a session, such as a status line or a hook, SHOULD give an account or a resolution in place of the
  name (B1), for the reason given in B2.
- The file is found through the environment (B1), so tools that disagree on `XDG_STATE_HOME` do not see each other's limits.

### Operations

- One entry per `(window, model)`. `model` is `null` (or absent) for a window covering all models, and otherwise Claude Code's own
  key for the limit (`opus`, `sonnet`, `fable`: the `scopeKey` of B2).
  - It is compared exactly and is not a model id: Claude Code does not say which ids a key covers, so a caller that starts from an
    id picks the key itself.
  - `until` is an RFC 3339 instant with upper-case `T` and `Z` or a numeric offset, and optional fractional seconds
    (`2026-10-09T14:00:00Z`, `2026-10-09T16:00:00+02:00`); instants are always compared as instants.
  - `updatedAt` is written as UTC with whole seconds.
- `markLimited(name, entry)` and `clearLimited(name, window, model)` read, merge and write under the A3 lock.
  - An `entry` needs a non-empty string `window`, a `model` that is `null` or a non-empty string, a valid `until`, and string
    `reason` and `updatedBy` if present; anything else is `INVALID_ENTRY` (checked after the account gate and before the login).
  - Merging keeps the new entry for a key when its `until` is equal or later, and the old one otherwise, then drops entries whose
    `until <= now`.
  - An entry for a new key is appended.
  - A past `until` in the new entry is dropped too.
- Everything else is preserved verbatim: other top-level keys, entries written by other tools (with their own keys, or without
  `reason` or `updatedBy`), entries that are not objects, and entries whose `until` cannot be read are carried through untouched.
- A limits file that is present but not understood is **never overwritten**: unparseable, not a UTF-8 JSON object, `version` other
  than `1`, ids other than the login's, `limits` present but not an array, nested deeper than 100 levels, not a regular file, or
  unreadable.
  - Writes fail with `STATE_FILE_INVALID`.
  - A file that is missing, or a link to a missing target, is empty.
  - `clearLimited` on a missing file writes nothing and returns `{limits: []}`.
  - A file without `limits` is an empty list.
- `available(name, now, {model})` is true when no entry applying to `model` has `until > now`.
  - An entry applies when its `model` is null or equals the given `model`; with no `model` only entries with a null model apply.
  - Reads treat any file they do not understand as empty, and ignore entries without a usable `until`.
- `limits(name)` returns the entries a read understands, in file order, past ones included, each as `{window, model, until,
  reason, updatedBy, updatedAt}` (`until` as stored; `model` null when absent; the others `null` when absent or not strings).
  - Entries that are not objects, lack a string `window` or lack a readable `until` are left out.
  - A file that is missing or not understood gives `[]`.
- `availableAt(name, now, {model})` returns the instant the account is next available, or `null` when it is available now: the
  latest `until` among the entries that apply to `model` (as in `available`) and are after `now`.
  - It is formatted as UTC `YYYY-MM-DDTHH:MM:SSZ`, with `.fff` (milliseconds, finer digits truncated) added only when the instant
    has non-zero milliseconds.
  - `null` also means "no limit known": a file that is not understood.
- Results are `{limits}` (the written list), `{available}`, `{limits}` for `limits`, and `{availableAt}`.

### Where entries come from

`markLimited` does not care: a tool may learn of a limit from anything, or have a person type it in.

- The limits file is the shared part, not the source.
- Two optional pure functions cover sources Claude Code has today.
- They never fail; input they do not understand gives no entries.
- Neither needs the other, and nothing else in this spec depends on either.
- `limitFromUsage(usage, now)` takes the result of `usage` (B2).
  - It looks at the windows `five_hour`, `seven_day`, `seven_day_opus` and `seven_day_sonnet`, in that order; the last two give
    `seven_day` with `model` `opus` or `sonnet`.
  - Then it looks at each row of `limits`, by `kind` and never by a label: `session` gives `five_hour`, `weekly_all` gives
    `seven_day`, and `weekly_scoped` with a `scopeKey` gives `seven_day` with that key as the `model`.
  - Other kinds give nothing.
  - Both are read because a source may have only one of them; when two give the same `(window, model)` there is one entry, in the
    place of the first, with the later `until`.
  - A window or row gives an entry when its `utilization` or `percent` is at least 100 and its `resetsAt` is an RFC 3339 instant
    later than `now` (compared before rounding), with `until` truncated to whole seconds as UTC `YYYY-MM-DDTHH:MM:SSZ`, `reason`
    `rate_limit` and `model` `null` unless given above.
  - Other windows do not limit Claude Code itself.
  - `null`, or a usage that is `stale`, gives none.
- `limitFromStatusLine(payload, now)` looks at `payload.rate_limits.five_hour` and then `payload.rate_limits.seven_day`.
  - A window gives an entry when it is an object whose `used_percentage` is a number of at least 100 and whose `resets_at` is a
    number of Unix epoch seconds later than `now` (compared before rounding): `{window: "five_hour" | "seven_day", model: null,
    until, reason: "rate_limit"}`, with `until` the reset instant truncated to whole seconds and formatted as UTC
    `YYYY-MM-DDTHH:MM:SSZ`.
  - Booleans and non-finite values are not numbers, and a reset after year 9999 is ignored.
  - A window below 100 is never limited, whatever extra usage allows.
- The result is `{entries}`. The caller adds `updatedBy` and passes each entry to `markLimited`.
- A `StopFailure` hook with `error: "rate_limit"` says that a limit was met but not until when, and it may be a short-lived
  refusal. Treat it as a reason to look at a source again, not as an entry.

## B6. Pools and ordered candidates

*Provisional*

What a pool is, who is in it and in which order is in [SPEC.md, 7](../SPEC.md#7-the-formats).

An account joins a pool with `"pool": "<pool>"` and optional `"priority": <int>` (default 0) in its
`.claude-code-multi-account.json` (A3).

- An account is in at most one pool.
- Members are `default` and the `ok` accounts whose spec file names the pool (an invalid `pool` names none, A3), counting each
  alias group once through its representative (A2), so `default` is a member only when it is not an alias of a named account.
- `pick(pool, now, {model})` returns the available member with the highest priority, ties broken by name bytewise (`default` is
  just a name here).
- `next(pool, current, now, {model})` returns the next available member after `current` in that order, wrapping; the candidates
  after `current` come first, then the ones up to and including `current`, so when only `current` is available it is returned.
- A `current` that is not a member starts from the top.
- Both return `null` when no member is available.
- In `next` and `nextFrom`, the candidates with the same login as `current` (B2, and `null` when settings replace it, B5) come
  after all the others, in their order: a limit belongs to the login, so they are no way around one, also when it has not been
  recorded yet.
- A bad pool name is `INVALID_NAME`, and an invalid spec file in any `ok` account (`default` first, then names), whether or not it
  names the pool, is `SPEC_FILE_INVALID`.
- Availability is B5's, so members with the same login are limited together.

`poolMembers(pool)` returns the member names in the order `pick` uses (priority descending, then name bytewise), ignoring
availability, with the same errors as `pick`.

An alias group is listed once, under its representative.

A marker list (A4) gives a project its own preference order, which pools cannot, since priority there belongs to the account.

Two helpers work on any ordered list, normally the `candidates` of a resolution:

- `pickFrom(candidates, now, {model})` returns the first available candidate, or `null`.
- `nextFrom(candidates, current, now, {model})` returns the next available candidate after `current`, wrapping, with the same
  rules as `next`; `null` if none. An alias group is one account (A2): `current` is matched to the first candidate that is the
  same account (so `default`, while the slot holds `work`, is `work`), candidates that are the same account as `current` are
  skipped until last, and a `current` that matches no candidate starts from the top.

Candidates are references, given back as they were given.

- Each is validated first, so an invalid one is `INVALID_NAME` even after an available one.
- A reference that cannot be followed is `IO_ERROR` (A2).
- A candidate that is undiscovered, dangling or unreadable, or that has an invalid spec file or another login than recorded (A4),
  is not an error but is never available: it is skipped.
- An empty list gives `null`.
- Pools are kept as they are.

## B7. Active slot (platform-gated)

*Stable on Linux. Provisional on Windows. Unsupported on macOS*

What the slot is and what every tool does with one is in [SPEC.md, 9](../SPEC.md#9-the-active-slot).

The slot is for users who want plain `claude` (and anything else that assumes `~/.claude`) to follow a switch.

- The slot is `~/.claude` as a link to an account's config dir plus `~/.claude.json` as a link to the `.claude.json` in it.
- For a managed home both go straight to the home, so no alias matters to the slot.
- Switching re-points the links; no credential is touched, so A1 holds.
- This works only where the login lives in a file inside the config dir, hence the gate.

### State of the slot

`slot()` returns `{state, name, home}`, with the id of a managed home (else `null`), and reports one of:

| State | Meaning |
|---|---|
| `unmanaged` | `~/.claude` is a real directory, or does not exist |
| `managed` (with `name`) | `~/.claude` links to a managed home, or to `~/.claude-<name>` (a name that is not `default`; the account dir may itself be a link), and `~/.claude.json` is a link whose target is exactly `.claude.json` in that same path (that target may not exist yet). `name` is the first alias of the home, or its id when it has none |
| `broken` | Anything else: `~/.claude` a file or a link to somewhere else, a missing or dangling account dir, a missing `~/.claude.json` link or one pointing elsewhere, a `.claude.json` in the account that is itself a link or not a file (a chain), or `.credentials.json` in the account being a link |
| `unsupported` | The login would not follow the link: `platform` is `darwin` (keychain), or Windows with Credential Manager in use (A1), or Windows where the process cannot create file symlinks |

The Windows path of this block (junctions, remove-then-create) is run on a real Windows machine by the tests of the libraries, but
not yet with Claude Code signed in.

- The slot operations work on `~/.claude` as the home path spells it, so a home path in decomposed Unicode on Linux is not
  supported for them (A1).
- Relative link targets are resolved against `$HOME`.
- Only `.claude.json` counts for the slot. A `.config.json` or `.claude-custom-oauth.json` (A1) is not looked at and does not
  change the state.
- `unsupported` takes precedence.
- In that state `adopt` and `activate` refuse with `SLOT_UNSUPPORTED` and never rewrite credentials; the user still has all of
  Part A and can run accounts side by side.
- `canCreateSymlinks` is an input of the library; the process wrapper sets it by creating and removing a file symlink in `$HOME`.

### What `adopt` and `activate` share

`adopt` takes a new name, and `activate` a reference to a home other than `default`: anything else is `INVALID_NAME`.

- Both return the recomputed `slot()`.
- Both run under `~/.claude-slot.lock` (A3 lock rules) and refuse with `SESSION_LIVE` while B3 reports a live session, or an
  unknown one unless `force` is set, in the account whose directory they are about to move or leave.
- Both take `exemptPids`, a list of pids whose session records the check skips: the caller asserts that those processes run with
  `CLAUDE_CONFIG_DIR` set to an account directory, or otherwise do not follow the slot, such as a helper that only receives
  messages and keeps a session record for that.
- A session started through the slot follows the links mid-conversation, so its transcript would continue in the other account and
  a token refresh would write one login into the other account's `.credentials.json`; only the caller can tell the two kinds apart
  (for example by reading each process's environment).
- Because B3 is best effort, this narrows the window; it does not close it.

### Adopt

`adopt(name, {force, exemptPids})` turns an `unmanaged` slot into a managed one: moves `~/.claude` to a new managed home and
`~/.claude.json` into it, then makes `name` its alias and creates both links.

- If `~/.claude` does not exist it creates the home (mode 0700) instead.
- A homes directory on another filesystem is `IO_ERROR`.
- Checks in order: `SLOT_UNSUPPORTED`, `INVALID_NAME`, `RESERVED_NAME`, `SLOT_STATE` (the slot is not `unmanaged`),
  `ACCOUNT_EXISTS`, `SLOT_CONFLICT` (both `~/.claude.json` and `~/.claude/.claude.json` exist, and one would replace the other),
  `SLOT_TARGET_INVALID` (a `~/.claude.json` or `~/.claude/.claude.json` that is not a regular file, or a linked
  `~/.claude/.credentials.json`, since the result would be `broken`), then the lock, all these checks again under it (A3), and the
  session check.
- So an `adopt` that waited for another one is `SLOT_STATE`.
- It MUST verify that links can be created before moving anything (a failed probe is `SLOT_UNSUPPORTED` on Windows and `IO_ERROR`
  elsewhere) and roll back every step if a later one fails, never over something that is there by then.
- What cannot go back makes it `IO_ERROR` (path: where it is now, the directory before the global config), and the message names
  every such place and where it belongs.
- It MUST look at what it has moved: after the first move the new home has to be a directory and not a link, and before the second
  `~/.claude.json` has to be a regular file still and nothing may be in its new place.
- Else it undoes what it did, and it is `SLOT_STATE`, or `SLOT_CONFLICT` for the last.
- It is `SLOT_STATE` too when something is where one of the two links has to go.
- When it stood still for longer than its lock lasts, somebody else may have finished an `adopt` meanwhile. Both would then be
  links into the new home, and the second move would replace the real global config.
- Without a `~/.claude.json` the link is created dangling, which is `managed`.

### Activate

`activate(name, {force, exemptPids})` re-points a managed slot.

- Checks in order: `SLOT_UNSUPPORTED`, `INVALID_NAME`, the account gate for the target, `SLOT_STATE` (the slot is not `managed`),
  `SLOT_TARGET_INVALID` (the target's `.credentials.json` is a link, or its `.claude.json` is not a regular file), then the lock,
  all these checks again under it (A3), and the session check on the account that is in the slot by then.
- It replaces `~/.claude.json` first and `~/.claude` second.
- Where renames can replace a link, each is created under a temp name and renamed over the old one; each rename is atomic, the
  pair is not, so a `claude` started in the moment between them sees the new global config with the old directory.
- On Windows a junction is a directory entry that a rename cannot replace, so `~/.claude` is removed and created again (a short
  gap in which it does not exist, under the lock and refused while sessions are live).
- Activating the account already in the slot is a normal success.
- When the second link cannot be replaced, the first is put back as it was, and no temporary link stays.
- The first is only touched when it is still the link that was just made.
- When it cannot be put back, it is `IO_ERROR` (path: `~/.claude.json`), and the message says where the link has to lead.
- When `~/.claude` was removed on Windows and cannot be made again, the message says the same of it.

### A slot that a kill has left halfway

It is repaired by hand, before `claude` is started again. Leftover `.claude.tmp.*` and `.claude.json.tmp.*` links can be deleted.

- After `activate`, `~/.claude.json` leads to the new account and `~/.claude` to the old one, which is `broken`. Make
  `~/.claude.json` a link to `.claude.json` in the directory that `~/.claude` links to, and activate again. On Windows `~/.claude`
  can be missing: make it a junction to the directory that `~/.claude.json` leads into.
- After `adopt`, the data is in a managed home that may have no name yet, which `homes()` lists. When `~/.claude.json` is still a
  regular file, move it into that home. Then make the links that are missing: `~/.claude` to the home and `~/.claude.json` to
  `.claude.json` in it. `addAlias` gives the home its name.

### While the slot is managed

- While managed, `default` is an alias of the slot account (A2): the slot account represents the group and `default` carries
  `aliasOf: "<name>"`.
  - Launching the slot account directly with `CLAUDE_CONFIG_DIR` uses the same `.credentials.json` and `.claude.json`, so there is
    still one login.
  - Because claims, pools and mapping use the representative, a binding to the slot account by name stays stable when the slot
    moves.
  - 0.3 tools report a slot that goes straight to a managed home as `broken` and refuse to switch it.
- The paths Claude Code hard-codes to `~/.claude` (A1) live in whichever account is in the slot, so device keys and consent state
  change with each switch.

## B8. Hops between accounts

*Provisional*

A hop moves a conversation from one account to another so that it continues there with its full context: B4 copies it, and `claude
--print --resume <id> --allow-account-switch` runs it on the new login with the same id. Without `--print` Claude Code asks, and goes on under a new id
([Finding a session to go on with](#finding-a-session-to-go-on-with)).

Claude Code records lineage within one account itself (`derived-from`); a hop record adds the step between accounts, which Claude
Code cannot see.

Moving a conversation to another organization lets that organization's admins read its history, which Claude Code warns about.

- A conforming tool MUST have the user's explicit choice before it acts on a plan whose `crossesOrg` is not `false`.
- This spec does not store that choice.

### The organizations of a conversation

`organizationsOf(session, account)` says whether to ask the user before `account` goes on with a conversation, or reads it, and how it goes on. It returns
`{ask, crosses, reason, from, to, resume}`.

- **When `ask` is `true`, a tool MUST ask the user** before the account goes on ([SPEC.md, 10](../SPEC.md#10-what-a-tool-must-never-do)). Most
  programs need only `ask` and `resume`, and `from`, `to` and `reason` for the question.

- `session` is an entry of `findSession` or `locateSession`. Its transcript is read now, whatever the entry says, since a stale
  answer could be a wrong `false`. One that cannot be read is `IO_ERROR` (path: the transcript), and a `transcriptPath` or `configDir` that is not
  absolute is `INVALID_ENTRY`.
- `account` is a reference or an account object ([B1](#accounts-as-arguments)), so also an account without a name.

What is compared:

- **The organizations seen** are that of `owner` and those in `orgsSeen` (B4), in this order.
- **That of the account** is `organizationUuid` of its `identity` (B2).
- One that does not fit the grammar for ids of a login ([SPEC.md, 1](../SPEC.md#1-terms)) is not known.
- **One of those seen is not known** when the transcript has one of these. It can be another organization, so the answer is then never
  `false`:
  - a line with `type` `session-owner` or `credential_org`, anywhere, whose `organizationUuid` is absent, no string, or does not fit;
  - such a line, whatever it has, as the last one without a newline, when it is a whole JSON object. It is not among the organizations
    seen, as in B4;
  - a line that is not strict UTF-8 JSON, or that the parser cannot follow since it is nested too deep, and has the text `session-owner` or `credential_org` in it, with or without a newline. A process
    that was killed while it wrote can leave half a line, and the next one goes on in the same line.

  Only `crosses` looks at that. The `owner` and `orgsSeen` of `locateSession` stay as they are, and so does `loginsDiffer` of `planMove`. A line that
  is too long for B4 is skipped here too, whatever it is.
- **Only lines that name an organization count.** What was said before the first of them, by an older Claude Code for example, went to an
  organization that nobody wrote down, and `crosses` does not show that: it is `false` when all that are named are that of the account.
- **The login may be replaced** when what is looked at shows one of these, and then nobody knows where the content goes:
  - `overriddenBy` of the account, as the account object of `detect` has it (A2), is not empty;
  - its `settings.json` sets `CLAUDE_CONFIG_DIR` to another directory (`CONFIG_DIR_REDIRECTED`, A1), since the credentials are then
    read from there;
  - that `settings.json` is there and cannot be read. One that Claude Code does not use (A4) replaces nothing.

  Looked at are the environment and the settings of the account. The settings of a project and managed settings are not, though they
  can replace the login too.
- **The login of the session may be replaced** when the same is so for the directory that the session is in (`session.configDir`), and `account` is another account.
  What was said there may have gone to somebody that the transcript does not name: Claude Code writes nothing about a key
  ([measured](BACKGROUND.md#hooks-the-status-line-and-who-a-session-belongs-to)). It only sees a key that is still set.
- **It is the same account** when `session.configDir` and the `configDir` of `account` are one directory (by `configDirKey`, or device and inode), or when the settings of
  `account` send its sessions there.

`crosses` is decided by the first row that matches:

| | `crosses` |
|---|---|
| That of the account is not known, or none of those seen is | `"unknown"` |
| One of those seen that is known differs from that of the account | `true` |
| The login of the account or of the session may be replaced, or one of those seen is not known | `"unknown"` |
| Else | `false` |

`reason` says why `crosses` is `"unknown"` or `to` is `null`, and is `null` else. The first that fits:

| `reason` | |
|---|---|
| `account_unknown` | That of the account is not known, for example because nobody is signed in |
| `account_login_replaced` | The login of the account may be replaced. Also when `crosses` is `true`, since `to` is `null` then |
| `session_login_replaced` | The login of the session may be replaced, and `crosses` is not `true` |
| `session_unknown` | None of those seen is known, or not every one of them, and `crosses` is not `true` |

`ask`:

- On another account it is `true` unless `crosses` is `false`.
- On the same account it is `true` when that of the account and at least one of those seen are known, and that of the account is not among them:
  somebody has signed in to another organization there since. That the login may be replaced changes nothing in this.
- On the same account it is `false` all the same when the session was **agreed for this account**, by a move. `crosses` stays `true`, and `planMove` does not look
  at this.
  - **What it misses:** a session that went to organization A, then to B, and goes on with A signed in again. Whether the transcript shows the order
    [is not known](BACKGROUND.md#hooks-the-status-line-and-who-a-session-belongs-to).
    The same goes for one that was moved here to B, went on with somebody else signed in, and goes on with B again.
  - It misses too when two accounts share one `projects` ([SPEC.md, 10](../SPEC.md#10-what-a-tool-must-never-do) forbids to make such a link) and the transcript names no
    organization: the session is in both, so both are the same account.
  - **Somebody who changed organization in the same directory** is asked for every older session, each time, since nothing records the answer. A program can remember it, by
    the session and `to.uuid`.
  - A library cannot tell a key that was always there from one that was set since. `reason` says `account_login_replaced` on the same account too, and a
    program can show it.

**Agreed for this account.** A tool asks before it moves a session to another organization, so a [hop record](#the-hop-record) shows that the user agreed to the login in it. The last
record (by file name, compared as bytes) with this session in `to` and this account counts, and no earlier one. It holds when all of these are so:

- `organizationUuid` in its `to` is known. A record without one shows no agreement to any organization, also when that of the account is not known now either: it can be
  another one than at the time.
- `accountUuid` and `organizationUuid` in its `to` are those of the login that the account uses now. An `accountUuid` that is not known, or does not fit the grammar, is
  equal only to one that is not known either. When the login may be replaced, neither is known.
- Every organization seen that is known is that of its `to` or its `from`. Another one shows that the session has been elsewhere since.

Whatever is in doubt asks once more. So a record that cannot be read, or a directory that cannot be listed, is as no record at all.

- **This account:** `home` in `to` is the id of the account. Or neither has one, and `account` in `to` is a name of the directory. So a managed account keeps it
  through a rename, and another one does not. An account without a name has no records.
- For another account it says nothing: not for one that shares the login, and not for one whose settings lead here.
- **Where a key or something else may replace the login**, a move is not remembered: the question comes at every resume there, as without a move. Where nobody is signed in
  `ask` is `false` and the flag is left out, so a refusal of Claude Code is the question.
- A record of 0.5 names the login also when a key replaced it at the time of the move. When the key is gone since, nobody is asked, though the question was not about that
  login.

The rest:

- `from` is a list of those seen that are known: those that differ from that of the account first, then the others, each once. It is empty when none is known.
- `to` is that of the account. It is `null` when it is not known and when the login may be replaced, so that a program does not name
  an organization that the content may not go to.
- Each is `{uuid, name}`. `name` is the `organizationName` in the `identity` of an account on this machine with that organization:
  first that of `account`, then those of `current`, `default` and `accounts` of `detect`. It is `null` when none has one that is not
  [blank](#reading-settingsjson). Show the `uuid` then.
- `resume` is `{cwd, args}`, to run `claude` with `args` in `cwd` on this account. It is `null` when Claude Code would not find the session with it.
  - So it is `null` when the session is in another account: use that of `moveSession`. And when it is in the directory of the account, and the settings of the account send
    its sessions elsewhere. It is not when they lead to `session.configDir`.
  - `cwd` is that of `locateSession`, `null` when no line has it.
  - `args` are `--resume <id>`, and `--allow-account-switch` when the `owner` and the login of the account differ or are not both known (`loginsDiffer`
    below), and `ask` is `true`, or `reason` is `null`, or the session was agreed for this account. So a session that was moved to a known login keeps the flag that `moveSession` gave.
  - **Use it only after the question of `ask`.** The flag takes away the check of Claude Code. So it is left out where something is not known and nobody is
    asked, for example when the user is signed out: if Claude Code then refuses, that refusal is the question, and a program shows it.

### Planning a move

- `planMove(ref, to)` describes a hop without changing anything. `ref` is parsed (A6), then the account gate for its account and
  for `to`, then `SAME_ACCOUNT`, then `CONFIG_DIR_REDIRECTED` (path: the `settings.json` of `to`, `target` as in the warning) when `to`
  [sends its sessions elsewhere](#an-account-that-sends-its-sessions-elsewhere): Claude Code would not find the session there.

From there on a plan gives each error that `moveSession` would give before it writes something.

- So a plan that is returned describes a move that can be made, as far as can be seen by looking.
- What the result can say itself is no error:
  - `SESSION_LIVE` is `sourceStatus` and `targetStatus`. The errors after it are given also when the session is live;
  - `SESSION_DIVERGED` is `diverged` in `targetHolds`, and `SESSION_EXISTS` is `other`.

The errors, in order: `IO_ERROR` and `DESTINATION_BLOCKED` for what cannot be looked at and for one folder under two names,
`SOURCE_BLOCKED` or `SESSION_NOT_FOUND` (B4 step 4; `SESSION_NOT_FOUND` also when `from` has other files of the session and no
`<id>.jsonl`), `DESTINATION_BLOCKED` (B4 step 6) unless `to` has a transcript under a slug where the source has none, and
`IO_ERROR` for an old location that would be replaced and that has a directory that cannot be listed.

An error that shows only while something is written, such as a full disk or a file that cannot be read, is not in a plan.

The newest source entry (the `locateSession` entries that are not behind a link, in their order) is the source.

Result:

- `sourceStatus`: the entry's `status`. It is at least `unknown` when `sessions` cannot be listed or a record cannot be read (B3,
  "Before something is changed"); `live` still wins. `locateSession` itself passes over them.
- `targetStatus`: B3's status for this session id in `to` (`live`, `unknown`, `dead` or `none`), since `moveSession` refuses a
  target copy that is in use. At least `unknown` in the same way.
- `targetHolds`: `none` when `to` holds no location of the id; `prefix` when `fastForward` would replace it (liveness aside);
  `diverged` when it would fail with `SESSION_DIVERGED`; `other` when it would fail with `SESSION_EXISTS`: `to` has a transcript
  under a slug where the source has none, or no transcript at all but other files.
- `loginsDiffer`: whether the source `owner` and `login(to)` (B2) are different logins: `true` or `false`, or `"unknown"` when
  `login(to)` is `null` or `owner` is not a known login. The same person in another organization is a different login.
- `crossesOrg`, `reason`, `from` and `to`: `crosses` and the other three of [`organizationsOf`](#the-organizations-of-a-conversation) for the source and `to`.
- `resume`: `{cwd, args}`, the entry's `cwd` and `["--resume", <id>]`, followed by `"--allow-account-switch"` unless
  `loginsDiffer` is `false` (so also when it is `"unknown"`: Claude Code refuses without the flag, and the flag is harmless when
  the logins are equal).

### Moving a session

- `moveSession(ref, to, {force})` performs the hop.
  - It makes the same checks as `planMove`, then `handoverSession(id, from, to, {fastForward: true, force})` (so a live source is
    `SESSION_LIVE` and a diverged target is `SESSION_DIVERGED`), then writes a hop record.
  - It returns `{hop, copied, skipped, resume}`, and `kept` when the handover has it.
  - Whether the session runs is looked at in the source and in `to` only. One that runs in a third account, as after a switch of `~/.claude`,
    does not stop the move: `status` of [`findSession`](#finding-a-session-to-go-on-with) shows it, so look at that first.

### The hop record

- A hop record is a file in `<state>/hops/` (B1), named `<at>-<n>.json` where `<at>` is `now` as UTC `YYYYMMDDTHHMMSSZ` and `<n>`
  the smallest integer from 1 for which no file of that name exists. It is created with exclusive create (`EEXIST` moves on to the
  next `n`), written and synced; directories are created as B1 says. [SPEC.md, 7](../SPEC.md#7-the-formats) shows the content.

`from` carries the source `owner`, `to` carries `identity(to)`, with `null` for what is unknown, and account names are group
representatives. When the login of `to` [may be replaced](#the-organizations-of-a-conversation), both ids in `to` are `null`: nobody knows then where the content goes.

- For a managed home `from` or `to` also has `home`, its id, as the last key.
- `at` is `now` in UTC with whole seconds.
- The file is compact JSON with keys in the order shown (and `account`, `sessionId`, `accountUuid`, `organizationUuid` inside
  `from` and `to`), followed by one `\n`, mode 0600.
- `planMove` and `moveSession` accept any name of an alias group in `ref` and in `to`.
- The clock is read before the copy.
- A failure to write the record after a successful copy is `IO_ERROR`; the copy stays, since the source is untouched and a copy
  alone is harmless.
- A missing parent of `<state>` outside the home directory is not created (`IO_ERROR`).

### Reading the records

`hopsOf(ref)` reads every file in `<state>/hops/` whose name matches `^[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json$` and returns the
records whose `from` or `to` has the ref's account and session id, sorted by file name, each with its `file` name added.

- A file that is not strict UTF-8 JSON, not an object, of another `version`, or without string `account` and `sessionId` in both
  `from` and `to` is skipped (it may be half written).
- A missing directory is an empty list; another listing or read failure is `IO_ERROR`.
- A side with `home` is that home whatever it is called now.
- One without it goes by its name: for a managed home every present alias matches, for another account the name as given, so a
  reference should use the group representative (A6).
- An account of `ref` that is gone is compared as given.

### Ancestors

`ancestors(ref)` walks back from a session, oldest first.

- At each step the parent of `account:id` is the `from` of the last hop (by file name) whose `to` is `account:id` and whose file
  name sorts before the hop through which the walk reached `account:id` (any hop for `ref` itself), with `via: "switch"`; so a
  round trip a to b and back to a is walked back through both hops and then into a's own lineage.
- If there is no such hop, it is the first entry with another session id in the `sessions` of the first line whose `type` is
  `derived-from` in that account's newest transcript of `id` (the scan rules of `locateSession`), counting only entries that are
  objects with a string `id` that fits the session id grammar, looked up in the same account, with that entry's `via` (`null` when
  it is not a string).
- The walk stops at a session without a parent, at a parent already visited with the same hop bound (the same session reached
  through the same hop, or through `derived-from` with no bound), after 1000 steps, or at a parent whose transcript is not found
  in its account.
- The result is `[{account, sessionId, via, found}]`: `via` is how this session continued from the previous entry (`null` for the
  first), and `found` is `false` only for a first entry whose transcript could not be found (removed by Claude Code's cleanup, for
  example).
- The last entry is `ref` itself.

Hops that start a new session instead (`--fork-session`, or a fresh session told to read the old transcript) are not specified
yet; their new id is not known until Claude Code runs.

## B9. Sharing between accounts

*Stable*

What a tool MUST NOT share is in [SPEC.md, 10](../SPEC.md#10-what-a-tool-must-never-do).

- Sharing the rest between accounts, by linking or copying, is a tool's job.
- Each file on that list belongs to one login or to one account's history. `skills/synced/` and `plugins/synced/` are Claude
  Code's own sync per login.
- Single keys of `settings.json` may be merged.
- B4 copying a session and B7 linking the slot are not sharing.
- Users do link `projects/`, so the operations that only read follow such a link (B4).
- A link target SHOULD be inside the home directory: Claude Code does not load a linked `CLAUDE.md` whose target is in the system
  temp directory.

## Conformance suite

Data driven. `conformance/cases/*.json` each describe:

- `platform` (`linux`, `darwin`, `win32`) and `caseInsensitive` (bool);
- a fake filesystem: dirs, files (text or base64 for bytes that are not UTF-8), symlinks, junctions, dangling links, FIFOs, with
  modes and with explicit inode identity where two paths must be the same directory;
- `env`, `cwd`, `home`, options, a fixed `now`, a process table and the caller's pid domain;
- an operation and the expected result, or the expected error code and path.

Every library runs every case, and `conformance/run.sh` fails on any divergence.

- Part A cases are mandatory; Part B cases apply to the blocks a library ships.
- Filesystem, keychain and process-table access sit behind interfaces the harness fakes, so every platform's cases run on Linux
  CI.
- Libraries take `{env, cwd, home, platform}` as inputs (A4), which is what makes this possible.
- Junction detection differs per language (Go 1.23 reports `ModeIrregular`, Python before 3.12 needs `is_junction`), so the fake
  layer, not the host OS, decides what a junction is.
- The fake filesystem refuses a rename over a Windows junction, as Windows does.
- Lock contention is tested with an immediate `LOCK_BUSY` (the clock never advances); real retry policies are not.
