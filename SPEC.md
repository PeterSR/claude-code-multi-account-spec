# Claude Code multi account spec: the contract

Draft v0.6.0.

Claude Code keeps a login, its sessions and its settings in one directory, `~/.claude`. The environment variable
`CLAUDE_CONFIG_DIR` points it at another one, so a person with two logins has two directories. Claude Code does not name them,
list them, or say which one a project should use. This document does, so that tools by different people agree when they share one
machine.

It is for anybody who builds such a tool, in any language, with or without our libraries. The [reference](docs/REFERENCE.md) has
the exact behaviour of our Go, TypeScript and Python libraries. When the two disagree, this document is right. The
[background](docs/BACKGROUND.md) says why it is like this, and which behaviour of Claude Code it relies on.

The words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119. The label under a heading says how much the section can still
change (section 12).

**One account.** This is the usual machine. Nothing has to be set up.

```
~/.claude/                 account "default": sessions, settings, login
~/.claude.json             its global config: who is signed in
```

**Two accounts.** The second one is there because somebody once ran `CLAUDE_CONFIG_DIR=~/.claude-work claude`.

```
~/.claude/                 account "default"
~/.claude.json
~/.claude-work/            account "work"
~/.claude-work/.claude.json
```

| If your tool | Read |
|---|---|
| reads sessions, settings or usage | 1, 2 |
| starts Claude Code, or shows which account applies | 1 to 4, 7 for claims and pools, 9, 10 |
| stores something about an account | 5 |
| writes a file that other tools read | 5 to 8 |
| changes what `~/.claude` leads to | all, and B3 and B7 in the reference |
| moves a session to another account | 7, 10, and B4 and B8 in the reference |

## 1. Terms

*Stable*

| Term | Meaning |
|---|---|
| **Account** | One config directory of Claude Code, as a tool addresses it |
| **Name** | What people on this machine call an account. It means nothing on another machine |
| **Login** | Who is signed in there: two ids, `accountUuid` and `organizationUuid` |
| **Config directory** | The directory with the sessions, the settings and, except on macOS, the credentials |
| **Global config** | The file that says who is signed in, `.claude.json`. Every account has its own |

A name says where something is. A login says who it is. Two accounts can have the same login, and another person can sign in to an
account later. To see whether two accounts are the same person, compare logins, never names or email addresses.

There are four kinds of account. Most tools never look at the kind. With several names the main name decides, but a managed
directory is always managed.

| Kind | What it is |
|---|---|
| default | `~/.claude`. Its name is `default` |
| plain | Another directory `~/.claude-<name>`, or a link with that name to a directory |
| managed | A directory with a fixed path and a meaningless id. Links `~/.claude-<name>` to it are its names (section 2) |
| custom | Any other directory. It has no name, claims nothing and is in no pool. Mostly a tool cannot find it and has to be given its path |

`~` is the home directory: `$HOME` when it is set and not empty, else the one in the user database. On Windows it is
`%USERPROFILE%`.

**The global config** is `~/.claude.json` for `default`, which is outside its directory. For every other account it is
`.claude.json` in the config directory. Exceptions:

- A regular file `.config.json` in the config directory is used in its place, also for `default`.
- When `CLAUDE_CODE_CUSTOM_OAUTH_URL` is set and not empty, the name is `.claude-custom-oauth.json`.
- A Claude Code that was started with `CLAUDE_CONFIG_DIR` set uses the file in that directory, whatever the directory is. With
  `CLAUDE_CONFIG_DIR=$HOME/.claude` that is `~/.claude/.claude.json` and not `~/.claude.json`.
- When `~/.claude` is a link, or another name leads to it, see the [table in section 2](#what-is-at-claude).

**The login** is in the object `oauthAccount` of the global config:

```json
{ "oauthAccount": { "accountUuid": "0b1c…", "organizationUuid": "77aa…", "emailAddress": "me@example.com" } }
```

It is known only when both ids are strings that match `^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`. Two logins are the same when both ids are
equal. An unknown login equals nothing. The **login key** is `<accountUuid>.<organizationUuid>`.

**Something can replace the login**, and then somebody else pays:

- a variable that holds more than [blanks](docs/REFERENCE.md#reading-settingsjson): `CLAUDE_CODE_OAUTH_TOKEN`,
  `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_PROFILE`;
- `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`,
  `CLAUDE_CODE_USE_MANTLE` or `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD` with the value `1`, `true`, `yes` or `on`, in upper or
  lower case;
- one of these in the object `env` of `settings.json` in the config directory, a setting `apiKeyHelper` there that is a text and
  not empty, or a `CLAUDE_SECURESTORAGE_CONFIG_DIR` in that `env` that leads to another directory. Values in that `env` are read
  as the text that JavaScript makes of them, so `true` and the number `1` count too. They go before the variables of the process.
  A file that Claude Code ignores replaces nothing: see [A4 in the reference](docs/REFERENCE.md#reading-settingsjson).

When that `env` sets `CLAUDE_CONFIG_DIR`, Claude Code keeps the sessions of this account in that other directory. Do not follow
it, but warn.

## 2. Where accounts are

*Stable. Provisional: names on macOS*

**Look at the entries of the home directory.** `~/.claude` is the account `default`. A directory `~/.claude-<name>`, or a link to
a directory, is the account `<name>`. There is no registry.

A name matches `^[a-z0-9][a-z0-9_-]{0,31}$` as a whole, with exactly this case, also where the file system ignores case. Other
names give no account name. When Claude Code has run on such a directory (see below), it is one of two things:

- `~/.claude-Work`, which fits but for its upper case, and `~/.claude-default`: list it as a custom account, also when it is a
  link that leads nowhere.
- Any other, such as `~/.claude-work.bak`: probably a copy. Do not list it, but a tool can warn.

### Which ones to list

Other programs keep data under such names, `~/.claude-mem` for example. So list a plain account only when Claude Code or a tool of
this spec has used it. That is when its directory has

- a regular file `.claude.json`, `.claude-custom-oauth.json` or `.config.json`. Links are followed, and one that cannot be
  followed counts too; or
- any entry with the name `.claude-code-multi-account.json`.

A managed account is always listed. For `default`, and any directory that `~/.claude` leads to, see the
[table below](#what-is-at-claude). A list has no fixed order.

```
~/.claude/            listed as default
~/.claude-work/       has .claude.json: listed as work
~/.claude-mem/        has neither: not listed
~/.claude-old         a link that leads nowhere: listed as old, not usable
```

- **An account that somebody names is not checked for this.** `mkdir ~/.claude-new` and a first start by that name have to work.
- An entry that is a file is no account. Neither is a link to one. `~/.claude-code-multi-account` is a marker (section 4) unless
  it is a directory.
- A link that leads nowhere, or a directory without search permission, is an account that is **not usable**. Choosing it is an
  error, except for `default`. It is listed under each of its names. Its files are not read, so it cannot stop another account
  from working.

### Managed accounts

A managed account can have several names, and a rename moves nothing. Its directory is `<data>/homes/h.<id>`, where `<id>` is 12
random lower-case hex digits. All tools share `<data>` and `<state>`:

| System | `<data>` | `<state>` |
|---|---|---|
| Linux, WSL | `$XDG_DATA_HOME`, else `~/.local/share` | `$XDG_STATE_HOME`, else `~/.local/state` |
| macOS | `~/.local/share` | `~/Library/Application Support` |
| Windows | `%LOCALAPPDATA%`, else `~\AppData\Local` | the same |

each followed by `/claude-code-multi-account`. A variable counts only when it holds an absolute path. A tool keeps files of its
own in `tools/<tool name>/` there, and only the names in this document are beside `tools`.

A name is a link in the home directory, a junction on Windows, with an absolute target:

```
~/.claude-work     -> ~/.local/share/claude-code-multi-account/homes/h.7f3a9c2e41b0
~/.claude-client   -> ~/.local/share/claude-code-multi-account/homes/h.7f3a9c2e41b0
```

- Read the link once. The account is managed when the normalised target ends in `claude-code-multi-account/homes/h.<id>`. No other
  file is needed. With a relative target it is a plain account.
- **On macOS a name is also a regular file** `<data>/aliases/<name>` with the id in it, `h.7f3a9c2e41b0`. ASCII whitespace around
  it is ignored. With other content the account is not usable. Look for names in both places. A link is a trap there (section 3),
  so make one only when the user asks.
- When such a file and `~/.claude-<name>` mean two different directories, using the name is an error. The user has to repair it.
- A managed account can have no name. It then goes by its id, claims nothing and is in no pool.

### Several names for one directory

Two entries are one account when they lead to the same directory, by device and inode. Give it once in a list, under its **main
name**: the first name in byte order, `default` only when there is no other. Claims, pools, login keys and records use the main
name. When one of the names links straight to a managed directory, all of them are names of that managed account.

**A name that follows `~/.claude`.** Some people keep a link such as `~/.claude-current` to `~/.claude`. While `~/.claude` is a
directory, that is a name like any other. While it is itself a link, a name whose link leads over that entry, however it is
spelled, is never the main name, and means the account that `~/.claude` leads to. When there is no such account that can be used,
the name is not usable.

### What is at `~/.claude`

Usually a directory: the first row. "Like `default`" means the first row in section 3.

| `~/.claude` is | Main name | Global config | Start it |
|---|---|---|---|
| A directory | `default` | `~/.claude.json` | like `default` |
| Missing, or a file | `default`. Listed only when `~/.claude.json` or `~/.claude-custom-oauth.json` is there | the same | like `default` |
| A directory, and `~/.claude-work` is a link to it | `work` | as `default`: `~/.claude.json`. As `work`: its own, else the same | as `default`: like `default`. As `work`: like `work` when it has its own, else like `default` |
| A link to the directory of `work`, plain or managed, but no managed slot | `work` | as in the row above | as in the row above |
| A link to a managed directory without a name, but no managed slot | `default` | the same, with the id in place of `work` | the same |
| A link to any other directory, such as one with dotfiles | `default` | `~/.claude.json` | like `default` |
| A link that leads nowhere, or a directory without search permission | `default`, not usable | `~/.claude.json` | like `default` |
| A managed slot (section 9) | that of the account there, `default` when it has no name | `.claude.json` in its directory | by its own row in section 3, also as `default` |

- "Its own" is one of the three files of section 1 in the directory. **Without one, setting `CLAUDE_CONFIG_DIR` to
  `~/.claude-work` makes the account look signed out.**
- The last column is for an account that something chose. When nothing did, see step 3 in section 4.

### References

Where a user or a file names an account, any of these can stand:

| Form | Example | Means |
|---|---|---|
| Name | `work`, `default` | That account |
| Id | `h.7f3a9c2e41b0` | That managed account |
| Login key | `<uuid>.<uuid>` | Every usable account with that login, but no custom one |
| Account uuid | `<uuid>` | The same, when they are all in one organization. Else it is an error |

A UUID is written with 8-4-4-4-12 hex digits and compared exactly. An account whose `settings.json` replaces the login is not
found by login. When one account is needed and several are found, it is an error.

A session in an account is written `<reference>:<session id>`, such as `work:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10`. The id matches
`^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`. With several accounts, show a session to people in this form. `claude --resume` takes the id
alone.

The account in front is binding: when it does not have the session, that is an error. For an id alone, several accounts can have a
copy. Unless the user chooses, a tool SHOULD take:

1. The account that the session last ran on, when the tool knows it. When that cannot be read, stop and say so. When it was deleted,
   go on with 2.
2. Else the account with the newest copy.
3. When several copies are equally new, of their accounts the one of the tool itself, then `default`, then any.

An account whose `settings.json` sets `CLAUDE_CONFIG_DIR` to another directory is not taken, since `claude --resume` does not look in it. When it is
the one in front or the one of 1, stop and say so. Before a session is resumed, look whether it runs in any of the accounts that have a copy, and
ask the user when it does or when that cannot be told.

### Making an account

Make a directory `~/.claude-<name>`, or a managed directory and then a name for it, with mode 0700. Claude Code asks for the login
at the first start.

- The name MUST be free: nothing may be at `~/.claude-<name>`, not even a link that leads nowhere. On macOS there may be no file
  with that name in `aliases` either.
- The name MUST NOT be reserved: `default`, `account`, `code-multi-account`, `swap-backup`, `profiles`
  ([list](spec/reserved.json)). An account that already has a reserved name works, with a warning.
- The directory MAY be a link to where the data is. Link the directory and never files in it. Only `.claude.json` MAY be a link,
  to the file itself and not to another link.

### What cannot be read is not missing

The home directory, `homes` or `aliases` can be there and not be listable. A link on the way to it can lead nowhere, as with a
drive that is not mounted. A list is then not complete, and says so. A tool that does not find an account says that it could not
look, and not that the account does not exist. A reference by login is an error, since it could fit an account that was not seen.

A stored directory that is not there was deleted only when the directory that held it can be listed. When it is a link, that is the one
that held its target. Otherwise it may be on a drive that is not mounted, and a tool stops and does not take another account in its place.
Right in `/Volumes`, `/mnt`, `/media`, `/media/<user>` or `/run/media/<user>`, where drives are mounted, a directory that is not there never
counts as deleted. One of these can be a link, such as `/mnt` to `/var/mnt`. Then that holds for what it leads to.

Deleted means that nothing is there now. Pass over such an account for a start or a search, and keep what was recorded about it: below a mount
point that stays, an account looks deleted while its drive is away.

## 3. Starting Claude Code as an account

*Stable*

Change the environment of the new process like this. For an account that `~/.claude` leads to, see the
[table in section 2](#what-is-at-claude) first.

| Account | `CLAUDE_CONFIG_DIR` | `CLAUDE_CODE_MULTI_ACCOUNT` |
|---|---|---|
| `default` | **unset** | `default` |
| plain | `~/.claude-<name>`, written out | the name |
| managed | the path of its directory, not of a link to it | unset |
| custom | the path as given | unset |

In every row, also unset `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`. Unset `CLAUDE_SECURESTORAGE_CONFIG_DIR` at every start, also when
nothing else is changed: it makes every account read the same login. On Windows, names of variables are compared without case.

```sh
# work, a plain account
env -u CLAUDE_CODE_MULTI_ACCOUNT_SOURCE -u CLAUDE_SECURESTORAGE_CONFIG_DIR \
  CLAUDE_CONFIG_DIR=/home/me/.claude-work CLAUDE_CODE_MULTI_ACCOUNT=work claude
```

- **Never set `CLAUDE_CONFIG_DIR` to `~/.claude`.** Claude Code then reads `~/.claude/.claude.json` and looks signed out. On macOS
  it also uses another keychain item. When the user has set it to that already, leave it.
- Always make the whole change. Claude Code does not read `CLAUDE_CODE_MULTI_ACCOUNT`, which only tells other tools what was
  chosen.
- **On macOS the login belongs to the text of the path.** The keychain item is named by a hash of `CLAUDE_CONFIG_DIR`, so
  `~/.claude-work`, `~/.claude-work/` and the path that a link leads to are three logins. That is why the path has one spelling:

```
plain     join(home, ".claude-" + name), normalised as text, no "/" at the end, in Unicode NFC
managed   the target of the link, normalised in the same way
```

Never replace the path of a plain account by its real path. When it has several names, use the one that was asked for, in both
variables. For NFC an implementation MUST bring its own tables of Unicode 16.0, since those of the language can be older. 

## 4. Which account applies

*Stable*

A tool that starts Claude Code in a directory, or shows the account there, goes through these steps. The first one that has an
answer decides. **An error is an answer too.** Never go on to the next step or to `default` after one.

1. The environment: `CLAUDE_CONFIG_DIR`, then `CLAUDE_CODE_MULTI_ACCOUNT`.
2. The working directory and its parents, the nearest first. At each level a marker file, then the claims of the accounts.
3. `default`.

```
~/dev/.claude-code-multi-account       contains: personal
~/.claude-work/.claude-code-multi-account.json   claims ~/dev/client

in ~/dev/client/api   -> work        the claim on ~/dev/client is nearer
in ~/dev/blog         -> personal    the marker in ~/dev
in ~/music            -> default     nothing found
```

A launcher that is told which account to use does none of this.

### Step 1: the environment

Usually both are unset, and step 2 follows. An empty variable counts as unset.

**`CLAUDE_CONFIG_DIR` is set.** Claude Code obeys it, so it decides, and a launcher leaves it as it is. To find the name of the
account, normalise the value as text and to NFC, and take the first that fits:

1. It is the config directory of a usable named account, or the path `~/.claude-<name>` of a link to a managed one. Compare
   without case where the file system ignores case: take that to be so everywhere but on Linux. Only `A-Z` are folded, here and
   everywhere.
2. It is `~/.claude`: `default`.
3. Its real path is that of an account. Named accounts go first, by name, and `default` last.
4. It is a managed directory without a name: its id.
5. Else, and always for a relative path, it is a custom directory without a name.

A path `~/.claude-<name>` gives that name, unless it follows `~/.claude`. Any other gives the main name. Read the global config
from the value (section 1). Warn when the value is not spelled as in section 3: on macOS that is another login.

**Both are set.** They have to mean the same account, or one of those that a login key fits. If they do not, it is an error.

**Only `CLAUDE_CODE_MULTI_ACCOUNT` is set.** It is a reference to one account, which has to exist and be usable. But no Claude
Code has been told about it:

- When `CLAUDECODE` is `1`, this process runs inside a Claude Code that runs as `default`. That is an error, but not when
  `~/.claude` is the directory of the account.
- Otherwise a launcher makes the change of section 3. A tool that only shows the account says that it is not applied yet, with
  the same exception.

**A shell hook** that makes the change of section 3 when the user changes directory also sets
`CLAUDE_CODE_MULTI_ACCOUNT_SOURCE=hook`. When it runs again, it ignores what it set itself, and unsets what it does not set anew.
A status line or any other program inside Claude Code MUST NOT ignore these variables.

### Step 2: the directory

Start at the real path of the working directory and go up to the root.

**A marker** is a file `.claude-code-multi-account` in the directory. Its first line that is not empty and does not begin with `#`
says which account applies:

| Line | Meaning |
|---|---|
| `work` | That account. Any reference will do. `default` undoes a marker or claim further up |
| `work, personal` | Two or more references in order of preference, none written twice. The first one applies, and a tool may offer the others |
| `@team` | An account of the pool `team` (section 7) |

- The file is UTF-8 and at most 1024 bytes long. A byte order mark at the start, `\r` at the end of a line, and spaces, tabs, `\v`
  and `\f` around a line or an entry are taken away first. Later lines are ignored.
- Any other content is an error, also in one entry of a list, and so is a file without such a line. So are a file that cannot be
  read and an entry that is neither a file nor a directory.
- A directory with that name, and a link that leads nowhere, are no marker.
- An account that does not exist or is not usable is an error. In a list this is only so for the first entry.
- **A marker in a git working tree is ignored**, whatever it is, with a warning, unless the user trusts such markers. A cloned
  repository must not choose who pays. A level is in a working tree when it, or a level above it, has an entry `.git`. So a
  repository in the home directory, as some have for their dotfiles, switches off every marker below it. Claims still work there.

**A claim** is a directory in the list `directories` in the spec file of an account (section 7). It applies to that directory and
all below it, also in a git working tree.

- Compare directories by device and inode, so links and other spellings match. Ignore a claim on a directory that does not exist.
- Two accounts that claim the directory of the same level are an error.
- When claims are looked at, a spec file that is not valid is an error, in any usable account with a name. It could change the
  answer.
- A launcher that cannot list the home directory, or `aliases` on macOS, cannot know the claims. That is an error.

**The login has to be the expected one.** When the spec file of the account that a marker or claim gives has a `login`, compare it
with who is signed in. Somebody else is an error, and so is a spec file that is not valid, since it could say who that has to be.
Nobody is fine, and so is a login that `settings.json` replaces. Warn when the global config cannot be read. When the environment
or step 3 gave the account, both errors are only warnings, but a launcher SHOULD ask first, or refuse when it cannot ask.

**The working directory is gone, or cannot be looked into.** That is an error when more than one usable account is listed, or the
home directory cannot be listed. Else it is a warning, and the levels above still count. For a level further up it is a warning at
most.

### Step 3: `default`

A launcher only unsets `CLAUDE_SECURESTORAGE_CONFIG_DIR` here, so a machine with one account is left as it is. In a managed slot,
see section 9. When some account is not usable, warn: its claims could not be read.

## 5. What to store about an account

*Stable*

| Store | For |
|---|---|
| The id of a managed account, or the name of a plain one | Saying on which account something was, such as a session in a record. Keep the name beside an id, to show it |
| The login | Something that belongs to the person, such as limits and usage, or that has to work on another machine |
| The path of the config directory as it is spelled in section 3, for a custom one as the user gave it | A choice of an account, to start it again later. Look up then which account it is, and make the change of section 3 for that one |
| The real path of the config directory | Grouping data that belongs to the directory, such as sessions or a cache. It stays the same when `~/.claude` is switched to another account. Do not start an account by it: on macOS that can be another login |

- **Read the email address, the organization and the plan when they are needed.** Do not write them to the spec file.
- Do not store the environment of section 3. Work it out at every start.
- Do not store a path that begins with `~/.claude/` when `~/.claude` is a link. It leads to another account after a switch.
- Never store a credential.
- An account that is not found is no reason to delete what was stored about it: its drive may not be mounted. Delete a record only
  when the directory it came from was just read and does not have it any more.
- The two ids identify a person. A tool SHOULD NOT send them where the user would not expect it.

## 6. Reading shared files

*Stable*

| File | Where | Section |
|---|---|---|
| Spec file | `.claude-code-multi-account.json` in the config directory | 7 |
| Limits | `<state>/limits/<login key>.json` | 7 |
| Limits without a login | `.claude-code-multi-account-state.json` in the config directory | 7 |
| Usage report | `<state>/usage/<login key>.json` | 7 |
| Hop record | `<state>/hops/<time>-<n>.json` | 7 |
| Marker | `.claude-code-multi-account` in any directory | 4 |
| Name on macOS | `<data>/aliases/<name>` | 2 |

All but the last two hold one JSON object in strict UTF-8, without a byte order mark or comments. For these:

- Ignore keys that you do not know, and **keep them when you write**.
- A file with another `version` than the number below is not valid. `1.0` is `1`, but `"1"` is not. 
- A file of more than 64 MiB (67108864 bytes) is not valid. Neither is a spec or limits file nested more than 100 levels deep,
  where the outer object is level 1.
- A time is RFC 3339 with an upper-case `T`, and `Z` or an offset such as `+02:00`. Fractions of a second are allowed, a second
  `60` is not. Compare times as moments and not as text.

What to do with a file that is not valid:

| File | When reading | When writing |
|---|---|---|
| Spec file | An error that names the file when claims or pools are looked at, and for the account that a marker gives. For an account that is given in another way, a warning (section 4). Never pass over it without a word | Refuse |
| Limits | As if it were empty | Refuse. Never overwrite it |
| Usage report, hop record | As if it were not there | A usage report is replaced |

A file that is missing is empty and no error.

## 7. The formats

*Stable: the spec file. Provisional: pools, limits, usage reports, hop records*

### The spec file

It is optional. Without it an account has no claims and is in no pool. `default` can have one, in `~/.claude`.

```json
{
  "version": 1,
  "label": "Personal",
  "createdAt": "2026-09-25T05:30:00Z",
  "directories": ["~/dev/personal", "/srv/site"],
  "pool": "team",
  "priority": 10,
  "login": { "accountUuid": "0b1c…", "organizationUuid": "77aa…" }
}
```

| Key | Meaning | Not valid when |
|---|---|---|
| `version` | Always 1. The only key that has to be there | it is anything else |
| `label` | Free text | |
| `createdAt` | When it was made, in UTC | |
| `directories` | The claims. `~/` at the start is the home directory, on Windows also `~\` | it is no list, or an entry is not absolute and does not begin with `~/` |
| `pool` | The pool that the account is in. Pool names are like account names. Any other value counts as if there were none | |
| `priority` | An integer, 0 when it is missing. A higher one goes first in the pool | it is no whole number between -(2^53-1) and 2^53-1. `2.0` is a whole number |
| `login` | Who should be signed in here (section 4) | it is not a known login (section 1) |

- An entry of this name that is not a regular file, or a link to one, is not valid either.
- On Windows a path is absolute when it has a drive letter, `:` and a separator.
- Write a claim below the home directory as `~/…`, with `/` also on Windows. Do not add one that another account has already.
- Write `login` when the user first signs in, or says that a new login is right.

**A pool** is a group of accounts that can stand in for each other. Its members are the usable accounts whose spec file names it,
each under its main name. The highest `priority` goes first, then the first name in byte order. A marker `@team` means the first
member that has no limit now (below) and where nobody else is signed in than its `login` says. When all have a limit, a launcher
takes the first one with the right login. When there is none, it is an error.

### Limits

A limit says that a login has used up its share until some time.

```json
{
  "version": 1,
  "accountUuid": "0b1c…",
  "organizationUuid": "77aa…",
  "limits": [
    { "window": "seven_day", "model": "opus", "until": "2026-10-09T14:00:00Z",
      "reason": "rate_limit", "updatedBy": "my-switcher", "updatedAt": "2026-10-06T20:01:00Z" }
  ]
}
```

- **The file belongs to the login and not to the directory.** All accounts with that login have the limit.
- `window` is Claude Code's name for the period, such as `five_hour` or `seven_day`. `model` is its key for a model, such as
  `opus`. `null`, or no `model`, means all models. `reason` and `updatedBy` are text for people.
- An account is available for a model when no entry with that `model` or `null` has an `until` later than now. A launcher that
  knows no model counts only the entries for all models. An account without a file is available.
- A usage report is never a limit by itself. Only an entry in this file is.
- An entry without a `window` or with an `until` that cannot be read is ignored when reading, and kept when writing.
- An account without a login uses the file in its own directory, without the two ids. So does one whose own `settings.json`
  replaces the login (section 1). When the global config is there but cannot be read, nobody knows whose limit it is: read that
  file too, but do not write.
- The file is not valid when the two ids are not those of the login, or `limits` is no list. Without `limits` it has no entries.

To add an entry, look for the first one with the same `window` and `model`. Keep the one with the later `until`, and the new one
when they are equal. Nothing of the other stays. Then drop the entries that are over. Leave everything else as it is. Write
`updatedAt` in UTC with whole seconds.

**When something else than the login was used**, a limit is not that of the login. It depends on what replaced the login (section
1):

- A variable in the environment of the session: a tool MUST NOT record the limit anywhere. This goes first when both are so.
- The account's own `settings.json`: record it in the file in the account's directory, never in that of the login. Do not
  record there what a usage report says.

**A status line or a hook** learns which account its session runs on from `transcript_path` in its input, since Claude Code can take `CLAUDE_CONFIG_DIR` out of its
environment: it is the config directory as it was given, and then `/projects/`. It MUST NOT record a limit when variables may have been taken out, so when
`CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` is set or the path is not in the directory that the variable names, or in `~/.claude` without one, and not when the session was registered (`sessions/<pid>.json`) in another
account than the path leads to: a link was changed then, and the limit can be that of the account before.

### Usage reports

This is how a tool tells the others how much a login has used.

```json
{
  "version": 2,
  "accountUuid": "0b1c…",
  "organizationUuid": "77aa…",
  "source": "my-monitor",
  "fetchedAt": "2026-10-06T20:01:00.000Z",
  "windows": { "five_hour": { "utilization": 42.5, "resetsAt": "2026-10-06T22:00:00Z" } },
  "limits": [ { "kind": "weekly_scoped", "scopeKey": "fable", "percent": 12, "resetsAt": null } ]
}
```

- `version` is 2 here. The ids have to be those in the file name, and `source` not empty. `fetchedAt` is when the numbers were
  true, and has to be there.
- `windows` goes by the name of the period. `limits` is Claude Code's own list, where `scopeKey` is a model key or `null`. What is
  not known is `null`. Percentages are not negative and SHOULD NOT be rounded up.
- A report replaces the whole file. A tool that knows `limits` SHOULD write them.

### Hop records

A hop is a session that was copied from one account to another to go on there. The record says where it came from.

```json
{"version":1,"via":"switch","at":"2026-12-21T03:14:07Z","from":{"account":"work","sessionId":"4f1c…","accountUuid":"0b1c…","organizationUuid":"77aa…"},"to":{"account":"personal","sessionId":"4f1c…","accountUuid":null,"organizationUuid":"9d02…"}}
```

- The file is `<state>/hops/20261221T031407Z-1.json`: `at` without punctuation, and the smallest number from 1 that is free. It is
  one line with `\n` at the end.
- `account` is the main name. A managed account also has `"home": "h.<id>"`, which then says which account it is. In `from` the
  ids are those of the owner that the session itself names, in `to` those of who is signed in there. `null` means not known, in `to`
  also when something may replace that login.
- Never change a record. Ignore files with other names.

## 8. Writing shared files

*Stable*

Two tools can write at the same time. So write the spec file and the limits in this way:

1. **Take the lock.** Make the directory `<file>.lock`. When it is there already, somebody else has the lock. A tool MAY try
   again, but MUST stop at some point and report it.
2. **Read the file again**, and everything else that the change depends on: where the account is, who is signed in, what others
   claim. What was read before the lock does not count any more.
3. **Write a new file beside it**, `<file>.tmp.<pid>.<12 random hex digits>` such as `….json.tmp.4711.9f2c61d07be4`, created
   exclusively with mode 0600. Flush it to disk and rename it over the old one. When something fails, remove it.
4. **Remove the lock**, also after an error.

Hold a lock only for a moment, far less than 10 seconds. Do slow work before you take it.

- The lock has the name of the file as this document gives it, also when the file is a link.
- When a limits file is a link, read the link once and write to its target. Do not replace the link.
- Make directories that are missing with mode 0700. When `default` is used but has no `~/.claude`, make that too.
- When step 2 shows that another file has to be written, because somebody else has signed in for example, remove the lock and
  begin again.

**An old lock.** A lock whose modification time is more than 10 seconds ago was left behind. Take it over like this, or two tools
could both do it:

1. Make the directory `<lock>.takeover`. When it is there already, the lock is busy. When that one is older than 10 seconds too,
   remove it and try again later.
2. Look at the age of the lock again. When it is gone or new, the lock is busy.
3. Remove the lock and make it again. When somebody was faster, it is busy.
4. Remove `<lock>.takeover`, also after an error.

**A file in `~/.claude` needs a second lock.** Somebody could make `~/.claude` lead to another account while you write. When the
lock of step 1 would be in the directory that is `~/.claude`, by this or another path to the same directory, take
`~/.claude-slot.lock` first and the lock of the file second. Release them in the other order. The first one can fail because the
home directory is not writable (`EACCES`, `EPERM`, `EROFS`). Go on without it when `~/.claude` is a real directory, as in a
container that mounts only that. When `~/.claude` is a link, or cannot be looked at, writing by a path through it is an error:
somebody outside a sandbox may still switch the link. The account can be written by its own path, which does not go through the
link.

**Without a lock.** A usage report is written as in step 3 only, and the last one wins. A hop record is created exclusively. When
its name is taken, use the next number.

**Not yours to delete.** A `.tmp.` or `.old.` entry beside a session belongs to a copy that is going on or was interrupted. An
`.old.` one can be the only copy that is left.

## 9. The active slot

*Stable on Linux. Provisional on Windows. Unsupported on macOS*

Some tools let plain `claude` follow a switch. `~/.claude` is then not a directory but a link, and `~/.claude.json` is one too:

```
~/.claude        -> ~/.local/share/claude-code-multi-account/homes/h.7f3a9c2e41b0
~/.claude.json   -> ~/.local/share/claude-code-multi-account/homes/h.7f3a9c2e41b0/.claude.json
```

| State | What is there |
|---|---|
| Not managed | `~/.claude` is a directory or is missing. This is the usual case |
| Managed | Both are links as above. The first leads to a managed directory, or to `~/.claude-<name>` of a plain account. The second leads to `.claude.json` in exactly that path, which may not exist yet |
| Broken | Anything else. Also when that `.claude.json` is itself a link or no file, or `.credentials.json` there is a link |

Only `.claude.json` counts here. The other two names of a global config (section 1) are not looked at.

This works only where the login is a file in the directory. A tool MUST refuse to make or switch a slot on macOS, and on Windows
when Claude Code uses the Credential Manager.

**Every tool:**

- In a managed slot, start the account by its own path, also when section 4 ends at `default`. A later switch then does not move
  the conversation to another account.
- A switch replaces two links, one after the other. A look in between sees two that do not fit together, and is right the next
  time. Read what you need, decide, and do not wait in between.
- A broken slot is repaired by the user. Do not switch it.

**A tool that switches:**

- It holds `~/.claude-slot.lock` during the switch, and looks at everything again once it has it.
- It MUST NOT switch while a session that follows the slot runs in the account that is there: the session would go on in the other
  account. One that was started by the account's own path does not follow it. When it cannot be told whether a session runs, the
  user has to insist. B3 in the reference says how to find running sessions.
- It replaces `~/.claude.json` first and `~/.claude` second, each by a new link that is renamed over the old one. On Windows the
  second one has to be removed and made again. When the second fails, it puts the first back.
- The links lead straight to a managed directory and not through one of its names.
- It touches no credential.

Turning a real `~/.claude` into a managed slot moves the user's data. Follow B7 in the reference for that.

## 10. What a tool must never do

*Stable*

- It MUST NOT copy or rewrite credentials to switch accounts.
- It MUST NOT refresh a token. That signs Claude Code out. Run `claude` under the account to get a new one.
- It MUST NOT start Claude Code after an error of section 4. It would run on the wrong login without a word.
- It MUST NOT copy or link any of these from one account to another, except to move one session or in the slot:
  `.credentials.json`, `.claude.json`, `settings.json` as a whole, `projects/`, `sessions/`, `file-history/`, `session-env/`,
  `tasks/`, `history.jsonl`, `skills/synced/`, `plugins/synced/` and the files of this spec. Single settings, `CLAUDE.md`, skills,
  agents, commands and plugins can be shared.
- It MUST NOT move a session to an account of another organization without the user's explicit choice, also when it only cannot
  rule that out. The admins there can read it. The same goes for a new session on such an account that is told to read the
  conversation, since its content is sent there too.
- Before a session goes on in the account that it is in, it MUST ask when it is known which organizations the session has
  gone to, and the one that is signed in there now is not among them. A session that was moved there with the user's choice, with the same
  login as now, needs no second question.
- It copies a session and leaves the original, and not while the session runs.

## 11. Conforming

*Stable*

A tool conforms when everything it does with accounts follows this document. There are no levels. It need not do everything here:
one that never writes needs no locks. When it meets something that it does not support, such as a pool, it says so and does not
guess.

The shared [cases](conformance/FORMAT.md) hold the same rules as data. They also check results and error codes of the libraries,
which the reference defines.

## 12. Versioning

| Label | Meaning |
|---|---|
| Stable | From 1.0, only a new major version changes it in a breaking way |
| Provisional | A minor version can still break it |
| Unsupported | It does not work on that system |

**Breaking** is:

- removing or renaming a name, a file, an environment variable, or an operation, result field or error code of the libraries;
- another result for the same input;
- reading a file of an earlier version in another way.

**Not breaking** is a new operation, a new optional key in a file or field in a result, and a new error or warning code. So a
caller ignores result fields and warnings that it does not know, and treats an error code that it does not know as an error.

A tool does not read a file with a `version` that it does not know (section 6). So the version of a file is raised only when an older
reader would get the file wrong. A new optional key does not raise it.

Every entry in the [changelog](CHANGELOG.md) says Breaking, New or Fix, and names its section.
