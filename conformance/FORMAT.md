# Conformance format

[SPEC.md](../SPEC.md) and [docs/REFERENCE.md](../docs/REFERENCE.md) (draft v0.6.0) are the authority. SPEC.md is the contract between tools,
and where the two disagree it is right. Section ids such as A2 and B1 are those of the reference. This file fixes the harness details they
leave to the suite (case syntax, fake filesystem, runner protocol, exact result shapes) so that
three libraries (Go, TypeScript, Python) can be held to byte-identical behaviour. Anything still
ambiguous is listed in [SPEC-GAPS.md](SPEC-GAPS.md). If a case and this file disagree, the case is
a bug; fix the case.

Layout:

- `conformance/cases/*.json` one case per file, prefix = spec section (`a2-`, `a3-`, `a4-`, `b1-` ...).
- `conformance/run.sh` runs every case against every available runner and compares.
- `conformance/validate_cases.py` checks that every case file is well formed.
- `conformance/gen/` holds the tables the case files are generated from.
- `spec/reserved.json` is read by runners from `$CONFORMANCE_REPO_ROOT/spec/reserved.json` (run.sh sets it
  to the absolute repo root; when unset use the working directory) unless the case carries its own
  `reserved` list.

## 1. Runner protocol

Each library ships a runner executable. Run from the repo root:

| Lang | Command | Must exist |
|---|---|---|
| Go | `go run ./go/cmd/conformance-runner` | `go/cmd/conformance-runner/` |
| TypeScript | `node typescript/dist/conformance-runner.js` | that file |
| Python | `uv run --project python python -m claude_code_multi_account.conformance_runner` | a `conformance_runner.py` under `python/` |

run.sh runs every runner with the repo root as working directory. For speed it builds the Go runner
once (`go build`) instead of calling `go run` per case. The runner reads ONE case JSON document on stdin, builds the fake world from it, runs the op, and
writes ONE JSON object on stdout, then exits 0. A non-zero exit, empty stdout or invalid JSON is a
failure. Output:

```
{"result": <value>}
{"error": {"code": "<CODE>", "path": "<path or null>", "message": "<free text>"}}
```

plus `"fs": {...}` (a full dump, section 3.6) for every write op, on success AND on error. Write ops
are `create`, `add_alias`, `rename_alias`, `remove_alias`, `confirm_login`, `publish_usage`, `handover_session`, `move_session`, `mark_limited`, `clear_limited`, `adopt`, `activate`,
`update_spec_file`, `claim`, `unclaim`. Read ops
MUST NOT change the fs and need not dump it.

The runner MUST NOT touch the real filesystem, the real clock, the real process table or the real
environment. Everything comes from the case. The library under test is called through its normal
public API with the fake FS, fake process table and fixed clock injected through the same
interfaces that REFERENCE.md requires.

### Comparison rules (implemented in run.sh)

1. Actual output and `expect` are compared after canonical key sort (object key order never matters;
   array order does, unless stated below).
2. Numbers compare by numeric value (`3` equals `3.0`).
3. Any array stored under a key named `warnings`, at any depth, is compared as a sorted list of
   `code` strings. Elements may be strings or objects with `code`; only the code counts, and the `target` and `state` when there is one: such a
   warning compares as the code, a space and that. Expected values in cases are written as plain code strings. The two others are
   `CONFIG_DIR_REDIRECTED`, as `{"code", "target"}`, or as a code when it has no target, and `ACCOUNT_UNAVAILABLE`, as `{"code", "state"}`.
4. For errors only `code` is compared, plus `path` if (and only if) the expected error has a `path`
   key. An expected `"path": null` means the actual path must be null or absent. `target` is always compared: only
   `CONFIG_DIR_REDIRECTED` can have one, and absent and null are the same. `message` is never compared.
5. `expectFs` (write ops): see 3.7.
6. For error cases the actual output must not contain `result`; for result cases not `error`.
7. After any write op, the dumped fs must contain no path whose last component contains `.tmp.` and
   no path ending in `.lock`, except paths the case's `expectFs` lists. A leftover temp file or lock
   is a failure. So is a path whose last component contains `.old.`, unless the case has it in `fs` or `expectFs`, or has an
   `unwritable` directory, which can keep an old copy from being removed.

## 2. Case file

```json
{
  "id": "a4-marker-basic",
  "description": "one sentence",
  "spec": ["A4 step 2.1", "A4 Marker parsing"],
  "platform": "linux",
  "caseInsensitive": false,
  "home": "/home/p",
  "cwd": "/home/p/proj",
  "env": {"CLAUDE_CODE_MULTI_ACCOUNT": "work"},
  "options": {},
  "now": "2026-10-06T12:00:00Z",
  "reserved": null,
  "fs": {},
  "processes": {},
  "callerPidDomain": "host-1",
  "op": {"name": "resolve", "args": {}},
  "expect": {"result": {}},
  "expectFs": {}
}
```

Required: `id` (equals the file name without `.json`), `description`, `spec` (non-empty list of
strings), `platform`, `caseInsensitive`, `home`, `cwd`, `env`, `options`, `now`, `fs`, `op`, `expect`.
Optional: `processes` (default `{}`), `callerPidDomain` (default `"host-1"`), `reserved` (default
null = use `spec/reserved.json`; else a list of names that replaces it for this case), `expectFs`.

- `platform`: `linux`, `darwin` or `win32`. Selects path flavour (posix or win32) and nothing else;
  `caseInsensitive` independently selects the filesystem's case behaviour (3.4).
- `cwd` can also be `null`: the working directory of the process has been deleted. The library then gets whatever its inputs
  use to say so.
- `home`, `cwd`: absolute paths in the platform's flavour. `home` is the `home` input (A4), used as
  given (not normalised by the runner; the library normalises through `join`).
- `env`: string to string map, the whole environment. Nothing else is visible to the library.
- `options`: A4 options `trustRepoMarkers` (bool), `ignoreHookEnv` (bool), `ceilingDirs` (list of
  absolute paths), plus two harness inputs: `canCreateSymlinks` (bool, default true; false models
  Windows without symlink permission, B7) and `userName` (string, the OS user name used by
  `credential_locations` when `env.USER` is unset, default none).
- `now`: RFC 3339 UTC, whole seconds. The fixed clock. The clock never advances.
- `processes`: process table, pid (decimal string) to `{"pidDomain": "<string>", "procStart": "<string>"?,
  "procStartFt": "<string>"?, "lookupError": true?, "env": {..}?}`. A pid absent from the table does not exist
  (a definite "no such process"); an entry with `lookupError: true` models a lookup that failed (error
  or timeout) and has no start markers. `env` is the environment that the process was started with; without it that cannot be
  read. `callerPidDomain` is the
  caller's own domain.
- `op.args`: per-op, section 5.

### Paths

- linux, darwin: posix. Separator `/`. Root `/`.
- win32: separator `\`; roots are drive roots `C:\`. Input paths may use `/`; the library must
  treat `/` and `\` as separators and produce `\`. UNC and `\\?\` are out of scope. A path is
  absolute on win32 only if it is `<letter>:` followed by a separator. `\x` and `C:x` are not.

**normalize(p)**, the Node `path.normalize` subset used everywhere: split on separators, drop empty
and `.` components, resolve `..` by popping (at the root it stays at the root), join with the
platform separator after the root prefix, no trailing separator except on a bare root. Win32 keeps
the drive letter case as given. `join(a, b...)` is normalize of the components concatenated with
the separator. `dirname`, `basename` are the obvious ones. `nfc(s)` is Unicode NFC. Canonical
path is `nfc(join(home, ".claude-" + name))`. A relative path is never absolute and never matches
an account.

**fold(s)** for case-insensitive comparison is ASCII lower-casing only (`A-Z` to `a-z`). Non-ASCII
characters compare exactly.

**Name grammar** is a full match (not a search, no trailing-newline allowance) of
`[a-z0-9][a-z0-9_-]{0,31}`. A pool name has the same grammar. In Python use `re.fullmatch`.

## 3. The fake filesystem

### 3.1 Case syntax

`fs` is a flat map from absolute path (platform flavour, already normalised: no `.` `..`, no
duplicate or trailing separators) to an entry object. Entry fields:

| Field | Applies to | Meaning |
|---|---|---|
| `type` | all | `dir`, `file`, `symlink`, `junction` (win32 only), `fifo`, `device` |
| `content` | file | UTF-8 text. Default `""`. Size is its UTF-8 byte length |
| `contentBase64` | file | The bytes, base64, for content that is not valid UTF-8. Exclusive with `content` |
| `mode` | all | octal string, e.g. `"0700"`. Defaults: dir `0755`, file `0644`, symlink and junction `0777`, others `0644`. Metadata only, never enforced |
| `target` | symlink, junction | link text, stored verbatim. Absolute, or relative to the directory containing the link |
| `inode` | dir, file | integer 1..999. Entries with the same `inode` and `dev` are the same object (3.2) |
| `dev` | dir, file | integer, default 1 |
| `unreadable` | any | true makes access fail with EACCES, see 3.5 |
| `unlistable` | dir | true makes only `readdir` fail with EACCES, see 3.5 |
| `unsearchable` | dir | true lets `readdir` work and every lookup inside fail with EACCES, see 3.5 |
| `denied` | all but dir | true makes every look at the entry itself fail with EACCES, see 3.4 |
| `unwritable` | dir | true makes adding, renaming and removing its entries fail with EACCES, see 3.4 |
| `mtime` | any | RFC 3339 UTC with up to three fractional digits, default `now`. Used by lock staleness and `sessions_for` |

Every ancestor of a key that is not itself a key exists implicitly as a plain `dir` (mode `0755`).
Every root that appears as the prefix of a key exists. A key whose ancestor is a non-dir, or whose
ancestor path passes through a link, is an invalid case (validate_cases.py rejects it). Links in
`fs` are only ever reached through lookup, never through key paths.

### 3.2 In-memory model

A tree of nodes. A dir node has `children`: name to node. A file node has bytes. A link node has a
`target`. Every non-link node has `(dev, ino)`. Load order: keys sorted by (component count
ascending, then bytewise). For each key, find the parent node literally (explicit or implicit
ancestors, no link following), create the node (reusing the existing node when `inode`+`dev` were
seen before), then insert it into the parent under its name. Auto inodes are 1000, 1001, ... in
load order. Two dir keys with the same `inode` share one node, so their children are the union of
the entries keyed under either path (a bind mount). Roots are separate nodes, one per root prefix
(compared with fold when `caseInsensitive`).

### 3.3 Operations the runner's FS must offer

All paths are normalised first. Every operation resolves its path by the walk in 3.4 and fails with
one of ENOENT, ENOTDIR, EACCES, ELOOP, EEXIST, EINVAL, EISDIR, ENOTEMPTY.

- `lstat(p)`: like `stat` but does not follow a link in the last component. Returns
  `{type, dev, ino, size, mode, mtime}` where `type` is `dir`, `file`, `symlink`, `junction`, `fifo`
  or `device`. A junction reports `junction`, never `symlink`.
- `stat(p)`: follows links in every component including the last. Max 40 link hops per call, the
  41st is ELOOP. Never returns a link type. A link whose target does not exist is ENOENT. A link
  with `unreadable: true` is EACCES on `stat` (and fine on `lstat`).
- `readlink(p)`: the stored `target` of a symlink or junction, else EINVAL.
- `readdir(p)`: follows links for `p`. Returns names in stored case, sorted bytewise ascending.
  EACCES if the dir is `unreadable` or `unlistable`. ENOTDIR if not a dir.
- `realpath(p)`: follows every link, returns the absolute path made of the stored-case names of the
  nodes actually reached, with the same errors and hop limit as `stat`.
- `open(p, flags)` and `read`: flags are `RDONLY`, `NOFOLLOW` (fail with ELOOP if the last component
  is a symlink or junction), `NONBLOCK`, `CREAT_EXCL_WRONLY`. Opening a directory for reading is
  EISDIR. A file with `unreadable: true` is EACCES on open. A fifo opens with `NONBLOCK` and then
  has no data (read returns 0 bytes); the library must never read it anyway (A4 marker parsing).
  `read(h, cap)` returns at most `cap` bytes. Content is compared and sized as UTF-8 bytes.
- `mkdir(p, mode)`: EEXIST if `lstat(p)` would succeed. Parent must be an existing dir. New dir has
  the given mode and `mtime = now`.
- `write`: `open(p, CREAT_EXCL_WRONLY, mode)` creates a file (EEXIST if present), `write(h, bytes)`
  fills it, `fsync` is a no-op.
- `rename(a, b)`: moves node `a` (any type, a dir takes its subtree) to `b`. `b` may exist only if
  both are non-dirs (replaced) or both dirs and `b` empty. On win32 a rename where `a` or `b` is a
  `junction` and `b` exists fails with EEXIST, as Windows cannot replace a directory entry. Parent of `b` must exist. The moved node
  keeps its `(dev, ino)`; a replaced node disappears. A write that creates a temp file and renames
  it over the target leaves the target with the temp file's mode and a new inode.
- `symlink(target, p, kind)`: creates a link node. `kind` is `file` or `dir`. On win32 `dir` creates
  a `junction` node, `file` a `symlink` node; elsewhere always `symlink`. EEXIST if present. The
  target text is stored verbatim; it need not exist.
- `rmdir(p)`: removes an empty dir (ENOTEMPTY otherwise), or a `junction` (the link, never its target). On any
  other non-dir it is ENOTDIR. `unlink(p)`: removes a non-dir that is not a junction.

### 3.4 Path lookup, links, case

Lookup of an absolute path: start at the root node for its prefix (ENOENT if that root is not in
the fs; `cwd`'s root and `home`'s root always exist). Process components left to right. For each
component: `.` is skipped; `..` pops to the parent (stays at a root); otherwise the current node
must be a dir (ENOTDIR) that is not `unreadable` (EACCES), and the child is looked up by name
(ENOENT). When `caseInsensitive` the lookup compares `fold(name)`; the stored name is kept and
returned by `readdir` and `realpath`. When not `caseInsensitive` names compare exactly. If the child
is a link and it is not the last component (or it is last and the operation follows), count a hop
(ELOOP past 40), then splice its `target` in front of the remaining components: an absolute target
restarts at that target's root; a relative target continues from the directory that contained the
link. On win32 targets and paths accept both separators.

`unreadable: true` on a dir: `lstat` and `stat` of the dir itself succeed, but `readdir` and the
lookup of any child inside it fail with EACCES. This is how a case writes a directory without permissions (mode `0000`); `mode`
alone does nothing. It cannot be combined with keys below that directory that a case expects to be read. On a file: `lstat`/`stat` succeed, `open` fails
with EACCES. On a link: `lstat` succeeds, `stat` fails with EACCES.

`unlistable: true` on a dir: `readdir` of it fails with EACCES and everything else works, also below it (mode `0311`).

`unsearchable: true` on a dir: `readdir` of it works and the lookup of any child inside it fails with EACCES (mode `0600`).

`denied: true` on anything but a dir: every operation of 3.3 whose path leads to this entry fails with EACCES, `lstat` and `readlink`
included. A link with it is not followed either. `readdir` of the directory names it, and everything beside it can be reached. A case
uses it on the marker path of a level that cannot be looked at while the one below can, and it says nothing about whether a real file
would be there. No case writes, renames or removes such an entry.

`unwritable: true` on a dir (mode `0555`): `mkdir`, `symlink`, `open` with `CREAT_EXCL_WRONLY`, `rename` (from or to), `unlink` and
`rmdir` of an entry directly in it fail with EACCES. An entry that exists still gives EEXIST where these would. Reading works, and so does
everything below its subdirectories. The dir itself can be renamed, and keeps the flag.

Two names that differ only by case in one dir are an invalid case when `caseInsensitive`.

### 3.5 Identity

Two paths are the same directory when `stat` of both succeeds and gives equal `(dev, ino)`. This is
the only identity test (A2 aliases, A4 claims). Link following happens in `stat`, so a link to a
directory has the directory's identity.

### 3.6 Dump format (runner output `fs`)

Same shape as the case `fs`: a flat map, one key per path reachable through the tree (not through
links), including implicit dirs and roots' children, with fields `type`, `mode` (always present,
four octal digits as a string), `content` (files; `contentBase64` instead when the bytes are not
valid UTF-8), `target` (links). `inode`, `dev` and `mtime` are
not required in the dump. Keys use the platform's separator and are normalised. A dir key appears
once per path it is reached by.

### 3.7 expectFs

A map path to either `null` (the path must not exist in the dump) or an object that is a subset
check: every field given must equal the dump's field. Allowed fields: `type`, `mode`, `content`,
`target`, and `contentJson` (the dump's `content` is parsed as JSON and deep compared with the
given value, key order irrelevant). Paths not listed are not checked, except for rule 7 above.

## 4. Fixed behaviours shared by every op

- **References** (REFERENCE.md A2): `name`, `from`, `to`, `current`, `candidates`, `names` and `ref` take every form. Below, `name` is what
  the reference leads to. `login`, `identity`, `usage`, `credentials`, `limits`, `available`, `available_at`, `mark_limited`,
  `clear_limited`, `live_sessions`, `session_of_pid`, `sessions_for` and `credential_locations` also take `detect` or `at` in place of `name`. `detect` is `"current"`, or a
  `key`: the runner calls `detect` and gives the library its `current`, or the entry of `accounts` with that key, as the account
  (REFERENCE.md B1, Accounts as arguments). `at` is a directory: the runner gives the result of `accountAt` for it. There is no gate then.
  No such account is the library's "no account". The id of a home made by `create` or `adopt` is always `h.0123456789ab`.
- **Account gate** (ops that take an account and read or write inside it): validate the form
  (`INVALID_NAME`), then for a name `default` is always present, and a name that follows `~/.claude` means the representative of the group of `default` (REFERENCE.md A2); otherwise the account must be discovered
  (`ACCOUNT_NOT_FOUND`, path = `join(home, ".claude-"+name)`), and not dangling or unreadable
  (`ACCOUNT_UNAVAILABLE`, same path). `env` and `credential_locations` gate only an account form. Pure ops (`canonical_path`, `os_dirs`, `project_slug`, `parse_session_ref`,
  `format_session_ref`, `limit_from_status_line`, `limit_from_usage`) do not gate; `locate_session` and
  `sessions_for_all` search the accounts of `detect` instead of taking one. `hops_of` and `ancestors` do not gate either: they read
  records, and the accounts they name may be gone.
- **Config home** of an account: `default` is `join(home, ".claude")`, a managed home its own path, another account its
  canonical path. All reads inside an account go through that path (links followed by the FS).
- **Global config file** of an account (A1): if `<config home>/.config.json` exists (`stat` ok and a
  file) it is that. Otherwise `.claude<suffix>.json` where suffix is `-custom-oauth` when
  `env.CLAUDE_CODE_CUSTOM_OAUTH_URL` is set and non-empty, else empty; for `default` it sits in
  `home`, for others in the config home. For an account that `~/.claude` leads to, that has none of `.claude.json`,
  `.claude-custom-oauth.json` and `.config.json`, and that is not in a `managed` slot, it is the file of `default` (REFERENCE.md A2), and `env`
  and the `launchEnv` of `resolve` give the change of `default`, and `credential_locations` those of `default`. For a `CLAUDE_CONFIG_DIR` value `V` (resolve, source
  `config-dir`), the same rule with `V` as the config home (`join(V, ...)`, not NFC normalised); a
  relative `V` has none.
- **Reading JSON files**: read the whole file as UTF-8 (strictly, invalid bytes fail), parse. A file longer than 67108864 bytes is a parse
  failure. A missing file, a non-file, a read error or a parse failure all count as "no data" for B2 reads
  (result `null`), and as invalid for spec files (A3). Spec files and state files are also invalid
  when nested deeper than 100 levels (the top-level object is level 1).
- **Reading `settings.json`** is the exception: a leading `EF BB BF` is dropped once, after a leading `FF FE` the rest is UTF-16LE, and invalid bytes are
  replaced by U+FFFD. The file is ignored as a whole when it is no JSON object, has an `env` that is no object or an `apiKeyHelper` that is no string (`null` is
  neither). The **text** of a value `v` in `env`: a string as it is; `true`, `false` and `null` as those words; a number `1` when it equals 1, else any
  text that is not empty and no word for yes; a list the texts of its entries joined by `,`, where an entry `null` is empty; an object not empty.
- **Blanks** are U+0009 to U+000D, U+0020, U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000 and U+FEFF. **Trimmed** in `overriddenBy` means
  without them at both ends.
- **Time**: instants are compared as instants. `now` is only whole seconds. When this suite writes
  a time it uses `YYYY-MM-DDTHH:MM:SSZ`, except `usage.fetchedAt` and `credentials.expiresAt`, which are
  `YYYY-MM-DDTHH:MM:SS.mmmZ`. An **RFC 3339 instant** (B5 `until`) matches
  `YYYY-MM-DDTHH:MM:SS(.f{1,9})?(Z|+HH:MM|-HH:MM)` with upper-case `T` and `Z`, a real calendar
  date, hour 0 to 23, minute and second 0 to 59 (no leap second), offset hour 0 to 23 and minute
  0 to 59.
- **Locks and atomic writes** (A3 file safety rules) as used by `create`, `mark_limited`,
  `clear_limited` and the slot ops. `lock(file)`: `mkdir <file>.lock` (mode 0700). If it exists and
  its `mtime` is more than 10 seconds before `now`, take it over: `mkdir <file>.lock.takeover`; `lstat` the lock again; `rmdir` it and `mkdir`
  it once more; `rmdir` the takeover directory, also on error. If the takeover directory exists, remove it when it is more than 10 seconds
  old, and fail with `LOCK_BUSY` either way. Any other
  `EEXIST`, including a lost race on that second `mkdir`, fails with error code `LOCK_BUSY` (path =
  the lock, never the takeover directory). When the lock is in `join(home, ".claude")` or in a directory with the same `dev` and `ino`, first
  `lock(join(home, ".claude-slot"))`, released last. When a step of that fails with EACCES, EPERM or EROFS, go on without it, unless the directory
  of the lock is `join(home, ".claude")` by its path and `lstat` of that is a link or fails other than with ENOENT: then it is that error. This is not for `adopt` and
  `activate`, whose lock it is, also when `join(home, ".claude")` is a link to `home`. With the lock held, the operation makes all its checks again on a fresh look (A3), and what this file calls "under the
  lock" follows. When the first checks of `adopt` or `activate` fail with anything but `SLOT_UNSUPPORTED`, `INVALID_NAME` or `RESERVED_NAME`, they go on
  to the lock and check again, so a fresh lock is `LOCK_BUSY` and comes before those errors. A lock that cannot be made for another reason
  gives the error of the first checks. A case cannot show the difference, since nothing changes meanwhile.
  The fake clock never advances, so there is no waiting: the suite pins immediate
  `LOCK_BUSY`, while real implementations MAY retry a bounded number of times first. The lock is
  named after the path as the spec names it (`<file>.lock`), not after a link target. Under the
  lock, if `<file>` is a symlink, `readlink` once and write to that target (relative targets resolve
  against the link's directory); the link stays. Write `<target>.tmp.<pid>.<12 hex>` with
  `CREAT_EXCL_WRONLY`, mode `0600`, then `rename` over the target. Finally `rmdir` the lock. The lock is
  released on error too. Every successfully written file ends with mode `0600`. Written JSON text
  format is free (tests parse it) but must be one JSON document.
- **Unexpected filesystem errors** that no rule above names are `IO_ERROR` (path = the path
  involved when known, else null).
- **Session liveness** (shared by `live_sessions`, `handover_session`, `adopt`, `activate`):
  a block means `SESSION_LIVE`. A session blocks when its status is `live`, or `unknown` and the
  op's `force` is not true. `force` never overrides `live`. `adopt` and `activate` first drop the session
records whose pid is in their `exemptPids` (matched on the pid of the file name, never on the session id),
then apply this rule to the rest.
- **Reserved names**: the list from `spec/reserved.json` (`names[].name`) or the case's `reserved`.

## 5. Operations

Common inputs for every op come from the case top level: `platform`, `caseInsensitive`, `home`,
`cwd`, `env`, `options`, `now`, `processes`, `callerPidDomain`, `fs`. Results are JSON values.
Unless noted, strings that are paths use the platform separator.

### Part A

**`canonical_path`** args `{name}`. Result `{"path": "<nfc(join(home, '.claude-'+name))>"}`. For
`default` the path is `nfc(join(home, ".claude"))`. Fails `INVALID_NAME` if the name fails the
grammar and is not `default`. Reserved names are allowed (pure function). Never touches the fs.

**`discover`** args `{}`. This is `list()`. Result:

```
{"accounts": [Account...], "conflicts": [Conflict...], "warnings": [Warning...]}
```

The accounts that are listed: `default` first when it is, then named accounts sorted bytewise by name.
Account:

```
{"name", "home": string|null, "configDir", "state": "ok"|"gone"|"unreadable"|"conflict", "hasSpecFile": bool,
 "hasGlobalConfig": bool, "aliasOf": string|null,
 "specError": null | {"code": "SPEC_FILE_INVALID", "path": "<spec file path>"},
 "warnings": [Warning...]}
```

Algorithm: `readdir(home)` (if it fails, the named list is empty). For each stored name `n` that
starts with `.claude-` and whose remainder fully matches the grammar with exact case and is not `default`: `lstat`
the entry, then `stat` it.

- lstat is dir, or lstat is link and stat gives a dir: state `ok`, or `unreadable` when `lstat` of `.claude-code-multi-account.json` in
  it fails with anything but ENOENT and ENOTDIR.
- lstat is link and stat fails ENOENT, ENOTDIR or ELOOP: dangling, and so is an alias file (macOS) whose home is not there or is no dir. `state` is then `gone`
  or `unreadable` by the rule of `account_at` for `configDir`. The same in `homes`, `detect` and the warnings of `launch_env`. Stat fails in any other way: `unreadable`.
- stat gives a non-dir (file, fifo, device): not an account. Top-level warning
  `{"code":"NOT_A_DIRECTORY","path":"<entry path>"}`, entry omitted from `accounts`. Not for `.claude-code-multi-account`, the
  marker file of the home directory.
- lstat itself fails (EACCES etc.): `unreadable`.
- A listed account whose name is reserved gets account-level warning `{"code":"RESERVED_NAME"}`.
  `default` never gets it.

Then the evidence rule of REFERENCE.md A2 leaves out accounts. It looks with `lstat` and `stat` and opens nothing.

Top-level `warnings` holds `NOT_A_DIRECTORY` entries, also for `~/.claude`, and `NAME_NOT_USABLE` entries: a directory whose name does not match
the grammar exactly (for example `.claude-Work`, `.claude-a.b`), or is `default`, that has evidence, and that is not the directory of an `ok` account
or a managed home. Other entries with such names are ignored silently.

`default` is `ok` when `~/.claude` is missing (then `hasSpecFile` is false).

When `readdir(home)` fails with anything but ENOENT, the entries in it other than `~/.claude` are not found and there is a
`LISTING_FAILED` (path = the home directory). On macOS the same holds for the directory with the alias files, where ENOTDIR is no
failure either.

`hasSpecFile`: `lstat(<config home>/.claude-code-multi-account.json)` succeeds and `stat` gives a regular file.
`hasGlobalConfig`: the effective global config file of section 4 exists as a regular file after
`stat`. Both are false when the account is not `ok`.

`aliasOf`: among accounts with state `ok`, group by `stat` identity of the config home. In a group
the representative is the first named member in name order that does not follow `~/.claude` (REFERENCE.md A2, A name that follows
`~/.claude`); `default` is the representative only when there is no such member. A name that follows it is listed with the `home`,
`configDir`, `hasSpecFile` and `hasGlobalConfig` of the representative, and never describes the directory itself. Every member other than the representative gets
`aliasOf` = the representative's name; the representative gets null.

Spec file: `<config home>/.claude-code-multi-account.json`. Absent (lstat ENOENT or ENOTDIR) means no spec file.
Present means: `stat` must give a regular file (a dir, a dangling link, an EACCES error, ELOOP are
all invalid), the content must be valid UTF-8 and parse as a JSON object nested at most 100 levels,
`version` must be the number 1, `priority` if present must be a number with an integer value
between -(2^53-1) and 2^53-1 (`2.0` is fine; `1.5`, `1e400`, strings and booleans are invalid),
`directories` if present must be an array of strings each of which is a valid claim. A valid claim
is an absolute path (section 2, Paths) or a string starting with `~/` (on win32 also `~\`), then
`join(home, rest)`; bare `~/` is `home`. `~`, `~user/...` and relative strings are invalid. Invalid
yields `specError` (and the account is otherwise listed normally). `label`, `createdAt`, `pool` and
unknown keys are not validated.

`conflicts`: for the accounts with state `ok`, valid spec, and only the representative of each alias
group, expand each claim (`~/` against home, then normalize), `stat` it (missing or error: ignored)
and group claims by identity. A group claimed by two or more distinct accounts is a conflict
`{"path": "<expanded claim of the first account in order>", "accounts": [names in order]}`
(order: `default` then names). Conflicts sorted by `path` bytewise.

**`resolve`** args `{}`. Implements A4 with these fixed details. Result:

```
{"account": str|null, "pool": str|null, "configDir": str|null, "canonical": bool,
 "reason": null|"alias-path"|"not-normalized"|"case-mismatch"|"default-via-config-dir"|"resolved-target"|"foreign",
 "source": "env"|"config-dir"|"marker-file"|"claim"|"default",
 "matchedPath": str|null, "exists": bool, "aliasOf": str|null,
 "candidates": [str...], "applied": bool, "globalConfig": str|null,
 "launchEnv": null|{"set": {..}, "unset": [..]}, "overriddenBy": [..],
 "ignoredMarkers": [paths], "warnings": [codes]}
```

Step 0: for each of `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_MULTI_ACCOUNT`, `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`, in that
order, an empty value is treated as unset and adds one `EMPTY_ENV` warning (so two empty vars give
two warnings). Other variables are not checked for emptiness (`CLAUDE_SECURESTORAGE_CONFIG_DIR` counts
as set even when empty, see `overriddenBy`). Then `ignoreHookEnv` and `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE ==
"hook"` unsets the other two.

Step 1 (M = `CLAUDE_CODE_MULTI_ACCOUNT`, V = `CLAUDE_CONFIG_DIR`):

1. M set and failing the grammar: `INVALID_NAME` immediately, before anything else (even if V is set).
2. V set: map it per `map_config_dir`.
3. Both set. They agree when the mapped account is not null and is the same account as M (same name,
   or both `ok` members of one alias group). If they do not agree: when M is not `default`, V is
   absolute and `nfc(normalize(V))` equals `canonical_path(M)`, run the account gate for M
   (`ACCOUNT_NOT_FOUND` path `join(home,".claude-"+M)`, or `ACCOUNT_UNAVAILABLE`); if that passes or
   the condition does not hold, `ENV_CONFLICT` (path null). When they agree, continue as "V set".
4. V set (alone or agreeing): `source: "config-dir"`, `configDir` = V verbatim, `canonical` and
   `reason` from the mapping, `exists` = `stat(V)` is a dir (false for a relative V, or on error),
   `globalConfig` from V (section 4), `matchedPath` null.
5. Only M set: the account gate for M (`default` is the default account; else `ACCOUNT_NOT_FOUND`
   path `join(home,".claude-"+M)`, `ACCOUNT_UNAVAILABLE`). `source: "env"`. If M is `default` or in
   `default`'s alias group: `applied` true. Otherwise: if `env.CLAUDECODE == "1"` then `ENV_CONFLICT`
   (path null); else `applied` false and the warning `ENV_NOT_APPLIED` is added.

Step 2 (no env selection): the walk, "The walk" below. Step 3: `account "default"`, `source "default"`.

Result fields by source:

- `env`, `marker-file`, `claim`, `default`: `canonical: true`, `reason: null`, `exists: true`,
  `configDir` is the account's canonical path (`join(home,".claude")` for default), `applied: true`
  (except step 1.5). `matchedPath`: marker path, or the claimed directory (the walk level's
  directory path, not the claim string), else null. `globalConfig` is the account's effective global
  config file (section 4).
- `candidates`: for a marker list the entries in order; `[account]` for a single name, claim, env,
  config-dir and default; `[]` for a pool and for a foreign config dir. `account` is `candidates[0]`
  whenever it is non-empty.
- Pool binding: `account: null`, `pool: "<pool>"`, `configDir: null`, `canonical: false`, `reason:
  null`, `exists: false`, `aliasOf: null`, `launchEnv: null`, `globalConfig: null`, `applied: true`,
  `source` `marker-file`, `matchedPath` the marker.
- Foreign config dir: `account: null`, `launchEnv: null`, `aliasOf: null`.
- `launchEnv` for an account is `env(name)` (below) with `set`/`unset` only. With source `config-dir` it is that only when it leads to the
  same global config file as the value, else the change that keeps the value (REFERENCE.md A4 Result). `overriddenBy` as
  `env` below, from the case env and the settings file at `<configDir>/settings.json` (for
  config-dir: `<V>/settings.json`; for a pool: none).
- `aliasOf`: as `discover`, for the resolved account (so `default` in a group with a named account
  reports the representative, and the representative reports null).
- Warnings: `EMPTY_ENV`, `NON_CANONICAL_CONFIG_DIR` (any mapping result with `canonical: false`,
  including foreign), `MARKER_IGNORED_IN_REPO` (one per ignored marker), `ENV_NOT_APPLIED`, `CANDIDATE_UNAVAILABLE` (one per unavailable later list entry; the warning's path
  is that entry's account path, compared by code only), and
  `RESERVED_NAME` when the resolved account is a named account whose name is reserved,
  `CONFIG_DIR_REDIRECTED` when `env.CLAUDE_CONFIG_DIR` in `<configDir>/settings.json` has a text (section 4) that is not empty and is relative or whose key
  is not that of `configDir` (with a `target` only when the value is a string), and `CWD_UNAVAILABLE`.
  `NOT_A_DIRECTORY` is never emitted by `resolve`.

**`map_config_dir`** args `{"value": "<V>"}`. The A4 mapping table on its own. Result
`{"account": str|null, "canonical": bool, "reason": ..., "warnings": [codes]}`. Candidates are
`default` and the discovered accounts with state `ok` (the `default` candidate only for rows 5 and
6). The canonical path of an alias of a managed home is the path of that home. Rows in order, first match wins:

1. `V` equals (exact string) a discovered ok named account's canonical path: `canonical true`.
2. `n = nfc(normalize(V))` equals `join(home, ".claude-" + name)` of an alias of a managed home, or `caseInsensitive` and the two are equal
   with `fold`: that account, `alias-path`.
3. `n` equals a named account's canonical path: `not-normalized`.
4. `caseInsensitive` and `fold(n)` equals `fold(canonical path)`: `case-mismatch`.
5. `n` equals `join(home, ".claude")` exactly: account `default`, `default-via-config-dir`.
6. `realpath(V)` succeeds and equals `realpath` of the config home of a candidate (named accounts
   in name order, then `default`): that account, `resolved-target`.
7. `n` is the path of a managed home without a name that is a directory with state `ok`: its id, `canonical` true and `reason` null when `V`
   is exactly `n`, else `not-normalized`.
8. `account null`, `foreign`.

A relative `V` (not absolute in the platform's sense) skips rows 2 to 7 and is `foreign`. Warnings
are `["NON_CANONICAL_CONFIG_DIR"]` when `canonical` is false, else `[]`.

**`parse_marker`** args `{"path": "<marker file path>"}`. Result
`{"kind": "none"|"account"|"default"|"pool"|"list", "name": str|null, "pool": str|null,
"candidates": [str...]}`. `candidates` is `[]` for `none` and `pool`, `[name]` for `account` and
`default`, and the entries for `list` (where `name` is the first entry). Algorithm (A4): `lstat`;
ENOENT or ENOTDIR or EACCES: `none`. `stat` (follow): fails with ENOENT, ENOTDIR or ELOOP: `none` (dangling); in another way:
`MARKER_INVALID`. A dir: `none`. Not
a regular file (fifo, device): `MARKER_INVALID` without opening. Regular: open `RDONLY|NONBLOCK`
(error such as EACCES: `MARKER_INVALID`), read at most 1025 bytes; more than 1024 bytes:
`MARKER_INVALID`. Decode UTF-8 strictly (invalid bytes: `MARKER_INVALID`, anywhere in the file),
strip one leading U+FEFF, split on `\n`, strip one trailing `\r` per line, trim each line (ASCII
space, tab, CR, VT, FF), skip empty lines and lines whose first character is `#`. The first
remaining line must be: a reference in any form of REFERENCE.md A2 (`account`), the literal `default` (`default`), `@`
plus a grammar-valid pool name (`pool`), or a list (below); else `MARKER_INVALID`. No remaining
line: `MARKER_INVALID`. Errors carry `path` = the marker path. Later lines are ignored. Never touches
anything else.

A line containing a comma is a list: split on `,`, trim each part with the same whitespace set.
Every part must be a reference, `default` included (so an empty part, `@pool` or
anything else is invalid) and there must be no duplicates; else `MARKER_INVALID`. A line with a
comma always has two or more parts, so `work,` is invalid (empty second part).

**`create`** args `{name}`. Write op. Order of checks: `INVALID_NAME`, `RESERVED_NAME`, then
`ACCOUNT_EXISTS` if `lstat(join(home,".claude-"+name))` succeeds (any type, a dangling link
counts; on a case-insensitive fs a differently-cased entry counts), path = that path, and on darwin also if there is an alias file of
that name, path = that file. Then
`mkdir` the managed home `H = <data>/homes/h.0123456789ab` mode `0700`, where `<data>` is `os_dirs().data` (missing parents as in
`move_session`), and atomic-write (section 4) `H/.claude-code-multi-account.json` with exactly the
JSON `{"version": 1, "createdAt": "<now>"}`. Then make the alias: `symlink(H, join(home,".claude-"+name), dir)`, and on darwin the file
`<data>/aliases/<name>` with the id and one `\n`, mode `0600`, in its place. When a later step fails, `H` is removed. Result
`{"name": name, "home": "h.0123456789ab", "configDir": H}`.
Error `path` for `INVALID_NAME` and `RESERVED_NAME` is null.

**`detect`** args `{logins?}` (default true). REFERENCE.md A2. Result:

```
{"accounts": [Account...], "current": Account|null, "default": Account|null, "unavailable": [Unavailable...],
 "complete": bool, "warnings": [Warning...]}
Account: {"name": str|null, "label": str, "home": str|null, "kind": "managed"|"plain"|"default"|"custom", "aliases": [str...],
          "configDir": str, "projectsDir": str, "globalConfig": str, "login": null|{"accountUuid", "organizationUuid"},
          "launchEnv": {"set": {..}, "unset": [..]}, "overriddenBy": [str...]|null, "key": str}
Unavailable: {"name", "label", "home", "kind", "configDir", "state": "gone"|"unreadable"|"conflict", "key"}
```

`label` is `name`, or without one `normalize(configDir)` with `home` at its start written as `~` (compared with `fold` when
`caseInsensitive`, and only up to a separator or the end). In `current` and `default` it is that of their entry in `accounts` or
`unavailable`. `projectsDir` is `config_dir_key(join(configDir, "projects"))`. `overriddenBy` is that of `env` below for this `configDir`,
without `CLAUDE_SECURESTORAGE_CONFIG_DIR` unless that comes from the settings (the same in `launch_env`), and null exactly when `logins` is false.

`default` is what `current` would be without `CLAUDE_CONFIG_DIR`, and `current` itself when that means `~/.claude` outside a managed slot.
`unset` is sorted bytewise. `configDir` and the `CLAUDE_CONFIG_DIR` of `launchEnv` in `current` are the variable's value as given. It
lists `home`, on macOS the directory with the alias files, and the homes directory. A `readdir` that fails with anything but ENOENT, or
ENOTDIR for the last two, gives a `LISTING_FAILED` (path = the directory), and `complete` is false. With no such failure and nothing
found the error is `CLAUDE_NOT_FOUND` (path = `join(home, ".claude")`). With one, and nothing found, it is `IO_ERROR` (path = the first
of them, in the order above). Then `~/.claude` in `unavailable` and a directory of `CLAUDE_CONFIG_DIR` in `unavailable` count as found
only when `lstat` of the path succeeds.

**`account_at`** args `{dir, logins?}` (default true). REFERENCE.md A2. The result is an `Account` as above with one more field, `"state": "ok"|"gone"|"unreadable"`, that of `configDir`.
For `p = configDir`, and `k = config_dir_key(p)`: `ok` when `stat(p)` gives a directory that can be looked into, `gone` when it gives
anything else that is no directory, `gone` when it fails with ENOENT or ENOTDIR while `readdir` of the parent of `k` succeeds,
`lstat(k)` fails with ENOENT, that parent is no directory for drives, and no link that was followed for `k` and does not resolve itself has `..` after another name than `.` and `..` in its target, and else `unreadable` (also when `k` is a root). Directories for drives,
not on win32, for `K = config_dir_key`: `K(/Volumes)`, `K(/mnt)`, `K(/media)`, every directory whose parent is `K(/media)` or `K(/run/media)`, and `K(m/<x>)` for
every name `<x>` that `readdir` of `m` = `/media` or `/run/media` gives (none when it fails). All are compared with `fold` when `caseInsensitive`. In `unavailable` of `detect` an entry whose link leads nowhere has the state of the same rule.
`INVALID_ENTRY` (path null) when `dir` is not absolute.

**`account_of_file`** args `{path, logins?, detected?}` (`logins` default true, `detected` default false). REFERENCE.md A2. Result `{"account": Account|null}`, with
`Account` as in `account_at`. `INVALID_ENTRY` (path null) when `path` is not absolute. With `detected` true the runner calls `detect` first, without logins, and gives
its result to the library, which must give the same answer.

A managed home without a name is left out when `stat` of it gives the device and inode of a listed account (state `ok` or `unreadable`) or of
a home with a bytewise smaller id. That holds for `homes`, `detect` and the references by login.

**`config_dir_key`** args `{dir}`. Result `{"key": str}`. `INVALID_ENTRY` (path null) when `dir` is not absolute. For `p = normalize(dir)`:

1. `realpath(p)` when that succeeds.
2. A root: `p`.
3. Otherwise `q = join(key(parent of p), last component of p)`. When `realpath` failed with ENOENT or ENOTDIR and `readlink(q)` succeeds, the
   answer is the key of its target (a relative one resolved against the parent of `q`), for at most 40 links in one call.
4. Otherwise `q`.

### A6 session references

**`parse_session_ref`** args `{ref}`. Pure; no account, no fs. `ref` splits at its first `:`. The part
before must fully match the name grammar (`default` is a valid name; reserved names are accepted) and the
part after must fully match the session id grammar `[A-Za-z0-9][A-Za-z0-9_-]{0,127}` (ASCII only). A
string without `:`, or whose parts fail, is `INVALID_SESSION_REF` (path null). Nothing is trimmed or case
folded, a trailing newline fails. Result `{"account": str, "sessionId": str}`.

**`format_session_ref`** args `{account, sessionId}`. Pure. The same two checks on the arguments
(`INVALID_SESSION_REF` for either). Result `{"ref": "<account>:<sessionId>"}`.

### The walk (A4 step 2)

0. `cwd` is null: `CWD_UNAVAILABLE` (path null) when more than one account is listed with state `ok`, an alias group counted once.
   Otherwise step 3 with the warning `CWD_UNAVAILABLE`.
1. `start = normalize(cwd)`. Levels: `start`, then each parent up to the root. If `ceilingDirs` is
   set, normalise each entry; a level whose directory equals (with `fold` when `caseInsensitive`) a
   ceiling entry is the last level.
2. `git[i]` = `lstat(<level i>/.git)` succeeds (any type; errors count as false).
3. A marker at level `i` is ignored in a git tree iff `trustRepoMarkers` is false and `git[j]` is true
   for some level `j >= i` within the walked levels (the level itself or any ancestor level the
   walk covers; the ceiling cuts the lookahead).
4. At each level from nearest: look at the entry `<level>/.claude-code-multi-account`. If `lstat` fails with ENOENT or ENOTDIR: no
   marker. If it fails in another way, count the accounts as in step 0. At level 0 more than one is `CWD_UNAVAILABLE` (path null), else
   the warning `CWD_UNAVAILABLE`. At another level more than one gives the warning `MARKER_UNKNOWN` (path = the entry), the first time
   only. Then go on to claims at this level. If it is a candidate marker (anything that `stat` shows as a non-directory: regular
   file, fifo, device; or a link where `stat` fails in another way than ENOENT, ENOTDIR or ELOOP; a dangling link and a directory are
   not candidates) and the level is in a
   git tree per 3 (and not trusted): append its path to `ignoredMarkers`, add warning
   `MARKER_IGNORED_IN_REPO`, do not read it, and go on to claims at this level. Otherwise run
   `parse_marker` on it; `none` falls through to claims; an error aborts the resolve; a result
   binds (`marker-file`).
5. Claims: load every account's spec file once (first time claims are needed), in order `default`
   then names, over discovered accounts with state `ok`. The first invalid spec file aborts with
   `SPEC_FILE_INVALID`, path = that spec file. Claims are not consulted if a marker bound at an
   earlier step, so an invalid spec file elsewhere is then invisible. Only the representative of
   each alias group claims. An account claims the level directory when `stat(<expanded claim>)` and
   `stat(<level dir>)` both succeed with equal `(dev, ino)`. One claimant binds (`claim`); two or
   more distinct claimants abort with `CLAIM_CONFLICT`, path = the level directory.
6. A binding target: every entry is looked up as in Step 1.5, in list order (`ACCOUNT_NOT_FOUND` path
   = the marker file path, or the level directory for a claim; `ACCOUNT_UNAVAILABLE` path = the
   account entry path); `default` is the default account; `@pool` is a pool result. A list binds its
   first entry, with `candidates` the whole list as written. Only the first entry is looked up as above;
   each later entry that is not a discovered `ok` account (undiscovered, dangling, unreadable) adds one
   `CANDIDATE_UNAVAILABLE` warning and no error.
7. No binding at any level: step 3.
8. The login of the account, for every source ("The login it is meant for", docs/REFERENCE.md A4). Its spec file invalid: for `marker-file` and
   `claim` `SPEC_FILE_INVALID` (path = the spec file), before anything about the login or the settings is looked at; for `env`,
   `config-dir` and `default` the warning `LOGIN_UNKNOWN`. Else, when the spec file has a `login` and the settings do not replace the login:
   another login in the global config is `LOGIN_MISMATCH` (path = the spec file), an error for the first two sources and a warning for the others; a global
   config that is there but is no readable JSON object is the warning `LOGIN_UNKNOWN`. A later entry of a list only ever gives the warning.

### Part B

**`select_accounts`** args `{names?, logins?}` (`logins` default true). Result `{"accounts": [Account...]}`, with `Account` as in
`detect` (REFERENCE.md B1). Without `names`: the account set of `locate_session`, `default` first, then by name, and `IO_ERROR` (path = the
directory) when `home`, or on macOS the directory with the alias files, cannot be listed as in `detect`. With `names`: the account gate
for each in order (and `ACCOUNT_UNAVAILABLE` for a `default` that is not `ok`, path = `join(home, ".claude")`), then its group's
representative, duplicates dropped.

**`launch_env`** args `{}`. Uses the case's `options`. REFERENCE.md B1. Result
`{"set": {..}, "unset": [..], "account": str|null, "source": str, "candidates": [str...], "warnings": [codes], "overriddenBy": [..]}`. The errors of `resolve`, `IO_ERROR` for a home directory, or
on macOS a directory with the alias files, that cannot be listed (path = it), and `ACCOUNT_NOT_FOUND` (path = the marker) for a pool
without a usable member.

**`apply_env`** args `{env, change: {"set": {..}, "unset": [..]}}`. Pure; only the case's `platform` counts. Result `{"env": {..}}`. On win32
names compare with `fold`. The environment is a mapping here, whatever a library takes. A name can begin with `=` on win32.

**`env`** args `{name, clearAuthOverrides?}`. Reads where the name leads and `settings.json`. Result `{"set": {..}, "unset": [..],
"overriddenBy": [..]}`. A plain account: `set` is `CLAUDE_CONFIG_DIR` = canonical path and
`CLAUDE_CODE_MULTI_ACCOUNT` = name. A managed home: `CLAUDE_CONFIG_DIR` = its path, and `CLAUDE_CODE_MULTI_ACCOUNT` is in `unset`.
`default`, and an account that only plain `claude` has used (section 4): no `CLAUDE_CONFIG_DIR` in `set`; `CLAUDE_CODE_MULTI_ACCOUNT`
= `default`; `CLAUDE_CONFIG_DIR` is in `unset`. Always in `unset`: `CLAUDE_CODE_MULTI_ACCOUNT_SOURCE`,
`CLAUDE_SECURESTORAGE_CONFIG_DIR`. With `clearAuthOverrides`: also `CLAUDE_CODE_OAUTH_TOKEN`,
`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`,
`CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE`, `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD`
and `ANTHROPIC_PROFILE`. `unset` is sorted bytewise ascending, no
duplicates. `INVALID_NAME` for a bad name. `overriddenBy`: the following, in this fixed order, those that
apply: `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
`CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`, `CLAUDE_CODE_USE_MANTLE`, `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD`, `ANTHROPIC_PROFILE`
(each if its value in `env` is non-empty when trimmed (section 4), for the six `USE_*` truthy, i.e. trimmed lower-case
`1`, `true`, `yes` or `on`, and the variable is not cleared. When `env` in `<config home>/settings.json` has the variable, only the text (section 4) of
the value there counts, whatever `env` has, and clearing does not remove it), then
`CLAUDE_SECURESTORAGE_CONFIG_DIR` (if present in `env`, even empty. When `env` in `settings.json` has it, only its text `t` there counts: empty stands for
`join(home, ".claude")`, only blanks is as if it is not there, and else it is listed when `t` is relative or its key is not that of the config home), `CLAUDE_CODE_CUSTOM_OAUTH_URL`
(if non-empty in `env`), `apiKeyHelper` (if `<config home>/settings.json` is not ignored and is a JSON object
whose `apiKeyHelper` is a non-empty string). Each name at most once.

**`credential_locations`** args `{name}`. Reads where the name leads, and on win32 the global config. An account that only plain `claude`
has used (section 4) has those of `default`. With `detect` or `at` the config home is the `CLAUDE_CONFIG_DIR` in `set` of the account's
`launchEnv`, in NFC and hashed as it is, and without one that of `default`, with no hash. `globalConfig` of the account then decides on
win32. No account is `ACCOUNT_NOT_FOUND` (path null). Result `{"locations": [...]}` of items
`{"file": path}`, `{"keychain": {"service", "account"}}`, `{"credentialManager": {}}`. `file` is
`<config home>/.credentials.json`.

- linux: `[file]`.
- darwin: `[keychain, file]`. `service` = `"Claude Code" + suffix + "-credentials"` for `default`;
  for a named account that plus `"-" + first 8 lowercase hex of sha256(utf8(config home))` where
  config home is the canonical path. `account` = `env.USER` if set and non-empty, else
  `options.userName` if set, else `claude-code-user`; replaced by `claude-code-user` if it does not
  fully match `[a-zA-Z0-9._-]+`. (`options.userName` stands for the OS user database entry the process
  wrapper reads.)
- win32: `[file]`, or `[credentialManager, file]` when Credential Manager is in use: `env.CLAUDE_CODE_FORCE_WINDOWS_CREDMAN == "1"`,
  or the account's global config (section 4) parses with `cachedGrowthBookFeatures.tengu_windows_credman === true`.

`suffix` is `-custom-oauth` when `env.CLAUDE_CODE_CUSTOM_OAUTH_URL` is set and non-empty.

**`identity`** args `{name}` or `{"resolve": true}`. With a name: account gate, then reads
`oauthAccount` from that account's global config. With `resolve: true`: runs `resolve` (its errors
are the result) and reads its `globalConfig`; a null `globalConfig` gives `null` and no gate runs.
Result `null` when there is no data or no `oauthAccount` object, else
`{"emailAddress", "accountUuid", "organizationName", "organizationUuid", "organizationType", "billingType",
"userRateLimitTier", "organizationRateLimitTier"}` from the `oauthAccount` keys of the same names; a missing key, or a value that is not a string
(number, boolean, array, object, `null`), is `null`. An empty string is a string and is kept.

**`login`** args `{name}` or `{"resolve": true}` (as `identity`). Result `{"accountUuid", "organizationUuid"}` from
`oauthAccount`, or `null` unless both are strings that match `[A-Za-z0-9][A-Za-z0-9-]{0,63}` as a whole. The login key
is `<accountUuid>.<organizationUuid>`.

**`resolve_reference`** args `{ref}`, **`homes`** args `{}` (result `{"homes": [...]}`), **`add_alias`** args `{ref, alias, link?}`,
**`rename_alias`** args `{alias, to}`, **`remove_alias`** args `{alias, link?}` and **`confirm_login`** args `{ref}` are the operations of
REFERENCE.md A2 and A3 with their results as written there.

**`usage`** args `{name, source?}` or `{"resolve": true, source?}` (as `identity`). The sources and their order are
REFERENCE.md B2. `source`, when given, makes the runner set the program's own usage source: a map from the login key
(`""` without a login) to a report; a missing key is `null`. The published report is a file in the case's `fs`.
`null` when no source answers. For a report the result is `{"source", "fetchedAt", "data": null, "windows", "limits", "stale"}`.

Claude Code's cache has `"source": "claude-code"` and works as follows. It reads `cachedUsageUtilization` from
the global config. Result `null` when absent or not an object, else `{"source", "fetchedAt": <string|null>,
"data": <the object verbatim>, "windows": {...}, "limits": [{"kind", "scopeKey", "percent", "resetsAt"}], "stale": bool}`. `fetchedAt` is `fetchedAtMs` (a number inside the object) as an RFC
3339 UTC string with exactly three fractional digits, `null` if `fetchedAtMs` is not a number.
`windows`: for each key of `data.utilization` (if that is an object) whose value is an object,
`{"utilization": <number or null>, "resetsAt": <string or null>}` from that value's `utilization`
(a number that is not a boolean) and `resets_at` (a string, kept as given); `{}` otherwise.
`stale` is true when `fetchedAtMs` is not a number (not a boolean), or `age = now - fetchedAtMs`
(milliseconds) is below 0 or above 3600000, or `data.accountUuid` (absent counts as undefined) is not
equal to the global config's `oauthAccount.accountUuid` (absent, or `oauthAccount` not an object, counts
as undefined).

**`publish_usage`** args `{login, report}`. Write op. Result `{"path": <the file>}`. The file holds
`version` (2), `accountUuid`, `organizationUuid`, `source`, `fetchedAt` (UTC, three fractional digits), `windows` and `limits` (`[]` when not given), mode `0600`. Errors
`INVALID_ENTRY` (REFERENCE.md B2).

**`credentials`** args `{name}`. Account gate. Reads `<config home>/.credentials.json` (never a keychain).
If `lstat` of the file shows a link: `null`. Otherwise read it as JSON; `null` when absent, unparseable
or not an object, or when `claudeAiOauth` is not an object with a non-empty string `accessToken`. Result
`{"source": "file", "path": <the file>, "accessToken", "expiresAt": <string|null>, "expired": bool,
"scopes": [strings], "subscriptionType": <string|null>, "rateLimitTier": <string|null>}`. `expiresAt`
is the number `expiresAt` (milliseconds since the epoch) as RFC 3339 UTC with three fractional digits,
else `null`; `expired` is `expiresAt <= now`, false when `expiresAt` is null. `scopes` keeps the string
elements of an array and is `[]` otherwise. No refresh token appears anywhere in the result.

**`live_sessions`** args `{name, records?}` (default false). Account gate. With `records` every entry also has `"record"`, the parsed
object of the file. Lists `<config home>/sessions`, takes files whose
name fully matches `[1-9][0-9]{0,9}\.json` (ASCII digits), parses each (a file that is not a JSON
object is skipped). Result `{"sessions": [{"pid": int, "sessionId": str|null, "status":
"live"|"dead"|"unknown"}]}` sorted by pid ascending. `pid` is the number from the file name.
`sessionId` is the file's `sessionId` if a string, else null. Status: if the file's `pidDomain` is
present and differs from `callerPidDomain`: `unknown`; else if `processes[pid]` does not exist:
`dead`; else if the file's `procStartFt` is a non-empty string: `live` if it equals the process's
`procStartFt`, else `dead`; else if the file's `procStart` is a string: `live` if it equals the
process's `procStart`, else `dead`; else (the pid exists but the file has no start marker):
`unknown`. An entry with `lookupError: true` gives `unknown` (checked after the domain test and after
the absent-pid test, before any marker comparison). A missing `sessions` dir gives an empty list.

**`handover_session`** args `{id, from, to, overwrite?, force?, fastForward?}`. Write op. Order of checks:

1. `id` must fully match `[A-Za-z0-9][A-Za-z0-9_-]{0,127}`: else `INVALID_SESSION_ID`.
2. Gate `from`, then `to`.
3. `from` equals `to`, or both are `ok` members of one alias group: `SAME_ACCOUNT`.
3a. What cannot be looked at (REFERENCE.md B4). For `from`, in this order: `lstat` of `projects`; when that is a plain dir `readdir` of it and
   `lstat` of each `projects/<slug>`; `lstat` of `file-history`, `session-env` and `tasks`; then the locations of the id under plain-dir
   parents. A failure other than ENOENT and ENOTDIR (so also ELOOP) is `IO_ERROR` (path = what was looked at), except for
   `projects/<slug>/<id>.jsonl` and `projects/<slug>/<id>`: then the slug is closed and has no locations. When a slug of `from` is closed
   and no other has `<id>.jsonl` as a regular file: `IO_ERROR`, path = `<id>.jsonl` in the first closed one, bytewise. Then the
   same looks at `to`: its layout, then 3b, then its locations under its own slugs. Then `IO_ERROR` with that path for the first closed slug of `from` under which `to` has a location,
   and then for the first closed one of `to` under which `from` has a location. Any other closed slug of `from` goes into `skipped` as
   `projects/<slug>`. "Has a location under a slug" goes by the names of 3b.
3b. One folder under two names (REFERENCE.md B4). When `projects` of `to` is a plain dir: take the slugs of `from` that have a location of the
   id (bytewise), then the closed ones (bytewise). For one that is not in the listing of `to` byte for byte, `lstat` it in `to`; a failure
   is as in 3a. When it is there, the listed entries with the same `dev` and `ino` go by this slug from here on, in the slugs, in the
   parents that are links or files, and in every path that is reported. When such an entry has got the name of an earlier slug, this
   slug stands for that name. After the checks of 3a: the first slug of `from` with a location that stands for the name of another one is
   `DESTINATION_BLOCKED`, path = `projects/<that slug>` in `to`. In step 8, after the directory `projects/<slug>` for a location is there,
   `lstat` it: the same `dev` and `ino` as that of another slug written to is the same error, and what was made is removed.
4. Parents: `projects`, each `projects/<slug>`, `file-history`, `session-env`, `tasks`. A parent that exists
   (`lstat`) and is not a plain `dir` (a link, a file) is never a location: nothing under it is read in
   `from` or written in `to`, and its relative path (`projects/<slug>`, `tasks`, ...) goes into `skipped`
   (for `from` only; a destination parent that is a link is handled in step 6). Source slugs: the
   plain-dir slugs of `from`. Source locations in `from`, by `lstat` (any type): `projects/<slug>/<id>.jsonl`
   and `projects/<slug>/<id>` for each source slug, `file-history/<id>`, `session-env/<id>`, `tasks/<id>`
   under plain-dir parents. Then look behind links: when `projects` is a link,
   each entry of it, else each entry that is a link, bytewise. The first where `lstat` of `projects/<slug>/<id>.jsonl` is a regular file that
   has a later `mtime` (whole milliseconds) than each `projects/<slug>/<id>.jsonl` among the locations that is a regular file, and the `dev` and `ino` of none
   of these, gives `SOURCE_BLOCKED`, path = `projects` or `projects/<slug>` in `from`. Without such a location any regular file there does.
   Else, when there is no such location: the first failure of these looks (`readdir` of a linked `projects`, `lstat`) other than ENOENT and ENOTDIR is
   `IO_ERROR`, path = what was looked at. Else, if no source location is a regular file or a dir: `SESSION_NOT_FOUND`.
5. `SESSION_LIVE` if `live_sessions(from)` has a session with `sessionId == id` that blocks (section
   4). Here, in 5a, `adopt` and `activate`: when `readdir` of `sessions` fails other than with ENOENT or ENOTDIR it is `IO_ERROR` (path =
   the directory), with `force` too. A file with a canonical name that `stat` shows as a regular file and that cannot be opened or read,
   or where `stat` fails other than with ENOENT or ENOTDIR, is a session with this id and status `unknown`.
5a. **Only with `fastForward` true and `overwrite` not true**, right after step 5 and before step 6: first
   `SESSION_LIVE` if `live_sessions(to)` has a session with `sessionId == id` that blocks (same rule as step 5, so
   `unknown` blocks unless `force`, `live` always); then `SESSION_EXISTS` (path null) when, for any plain-dir slug of
   `to` (taken in slug order), `projects/<slug>/<id>.jsonl` is a regular file by `lstat` in `to` and is not a regular
   file in `from` (absent, a link or anything else). Such a destination transcript has no source counterpart to compare
   with and would be deleted. Nothing is changed.
6. For each source location, in list order, check the destination parents it needs in this order:
   `projects` then `projects/<slug>`, or `file-history`, `session-env`, `tasks`. A parent that
   exists (`lstat`) and is not a plain `dir` (link, file) fails with `DESTINATION_BLOCKED`, path =
   that destination parent. This is before `SESSION_EXISTS`, after `SESSION_LIVE`, and independent of
   `overwrite`. A destination parent that is a link but needed by no source location is ignored and
   not reported.
7. Destination locations: the five kinds under the union of the plain-dir slugs of `from` and of `to`
   (slugs that are links in `to` excluded), by `lstat` (a link at the location counts). If any exists
   and not `overwrite`: with `fastForward` (below) the existing locations may be replaced, otherwise
   `SESSION_EXISTS`.

   **Fast-forward** (`fastForward` true and `overwrite` not true). Take the source slugs (the plain-dir
   slugs of `from` that hold a location of the id) sorted bytewise. A slug is a pair when
   `projects/<slug>/<id>.jsonl` is a regular file by `lstat` in `from` and also in `to` (a link, a directory
   or anything else at the destination is not a pair). For each pair, in slug order, read both files
   whole (`O_NOFOLLOW`; a read error is `IO_ERROR`, path = the file that failed). The destination is a
   prefix when its bytes equal the first `len(destination)` bytes of the source (equal content and an empty
   destination are prefixes; a longer destination is not; the comparison is bytewise, not by line or
   character). The first pair whose destination is not a prefix fails with `SESSION_DIVERGED`, path =
   that destination transcript (`join(<to config home>, "projects", <slug>, <id> + ".jsonl")`), and
   nothing is changed. If there is at least one pair and none diverged, the handover proceeds as if
   `overwrite` were set (step 9 removes every destination location of the id). With no pair step 7
   applies unchanged (`SESSION_EXISTS` when any location exists). With `overwrite` true `fastForward`
   is ignored and nothing is compared.
7a. When destination locations are going to be replaced: walk each of them with `lstat` and `readdir`. A failure is `IO_ERROR` (path =
   what failed) and nothing is changed.
8. Plan the copy by walking every source location with `lstat` (links are never followed): a
   directory is walked in `readdir` order, a regular file is read and kept with its mode, anything
   else (symlink, junction, fifo, device) is recorded in `skipped` and not copied. A read error
   anywhere is `IO_ERROR` (path = the path that failed) and nothing at the destination has been
   changed.
9. Build each copy as `<location>.tmp.<suffix>`: directories with mode `0700`, files with their mode. Then the swap. With `overwrite`,
   `rename` every existing destination location to `<location>.old.<suffix>` (a link itself, its target untouched), transcripts
   (`projects/<slug>/<id>.jsonl`) last. With `fastForward` (and not `overwrite`) read each pair again, the `.old.` file and the `.tmp.`
   copy: no longer a prefix is `SESSION_DIVERGED` (path = the location), a read error `IO_ERROR` (path = the location), both after the
   undoing below. `rename` every copy to its location, transcripts first; when `lstat` shows something there it is
   `SESSION_EXISTS` (path null). Remove the `.old.` ones and ignore what fails. With `fastForward`, compare each pair again before that, the
   `.old.` file and the one now at the location: one that is no longer a prefix, or cannot be read, stays. When a `rename` fails: `IO_ERROR` (path = the
   location), after renaming everything back in reverse order and removing the copies and the directories that were made. `lstat` each
   place first and do not rename when something is there or `lstat` fails other than with ENOENT or ENOTDIR. When an
   `.old.` one is not renamed back, the error is `IO_ERROR`, path = the first such `.old.` path in the order in which they are renamed
   back. Never touch `from`.

Result `{"copied": [relative file paths, `/` separated, relative to the config home, sorted
bytewise], "skipped": [relative paths of skipped entries, sorted bytewise]}` (`copied` is files
only). `"kept"`, the full paths of the `.old.` transcripts that stayed by the last comparison, is there only when it is not empty. No
case can make that happen.

**`mark_limited`** args `{name, entry}` or `{"resolve": true, entry}` (as `identity`; no `configDir` or `globalConfig` is
`ACCOUNT_NOT_FOUND`) with `entry = {"window", "model", "until", "reason",
"updatedBy"}` (`model` may be null). Write op. Account gate, then entry validation (`INVALID_ENTRY`,
path null): `window` a non-empty string, `model` null or a non-empty string, `until` an RFC 3339
instant (section 4), `reason` and `updatedBy` strings if present. Then `STATE_FILE_INVALID` with the path of the global config when that is
there (`stat` does not fail with ENOENT or ENOTDIR) but is not a readable JSON object. An account whose `settings.json` replaces
the login counts as having none, and skips that check. The limits file is
`<state>/limits/<login key>.json` when the account has a login (the directory is created as `move_session` creates
`hops`, before the lock), else `<config home>/.claude-code-multi-account-state.json`; "state file" below and in the
next operations means that file. Under the lock (section 4) read the file: if `stat`
fails with ENOENT or ENOTDIR (also a link with a missing target) the state is
`{"version":1,"limits":[]}`, with the ids of the login if there is one; any other failure to read, a non-file, invalid UTF-8, unparseable or too
deeply nested JSON, a non-object, `version` that is not the number 1, ids that are not the login's, or `limits` present but not an
array: `STATE_FILE_INVALID` (path = the state file, lock released, nothing written). A missing
`limits` is `[]`. The entry gets `updatedAt` = `now` and a null `model` if absent. Merge: key is
`(window, model)` (a missing model is null; entries that are not objects or lack a string `window`
have no key and never match); if an existing entry has the key, the new one replaces it when `new.until
>= old.until` (instants; an old entry with an unreadable `until` is replaced), otherwise the old one
stays; a new key is appended. Then drop every entry whose readable `until <= now`. All other entries
and keys are written back exactly as read. Write `{"version":1,"limits":[...]}` preserving other
top-level keys. Result `{"limits": [...]}` (the written list).

**`clear_limited`** args `{name, window, model}` (`model` may be null). Write op. Account gate.
If `lstat` of the state file fails with ENOENT or ENOTDIR: no write, result `{"limits": []}`. In another way: `IO_ERROR` (path = the
state file). Else the same locked
read-merge-write with the same `STATE_FILE_INVALID` rule: remove the entries with that key, drop
entries whose readable `until <= now`, write, result `{"limits": [...]}`.

**`available`** args `{name, model?}`. Account gate. Result `{"available": bool}`. Entries from
the state file; a file that is missing or not understood (any condition of `mark_limited` that gives
`STATE_FILE_INVALID`) has none. Entries that are not objects or have no readable `until` are ignored.
An entry applies when its `model` is null or absent or equals the given `model`; with no `model` given
only entries whose `model` is null or absent apply. Available iff no applying entry has `until > now`.

**`pick`** args `{pool, model?}`. Result `{"account": str|null}`. `INVALID_NAME` for a bad pool
name. Members: `default` and the discovered ok accounts whose spec file is valid and has
`"pool": "<pool>"`. An invalid spec file in any ok account (default first, then names) is
`SPEC_FILE_INVALID` (path = the spec file), whether or not it names the pool. Alias group
duplicates are not members (only the representative of each group counts). Priority is the spec's
integer `priority`, default 0. Order: priority descending, then name bytewise ascending (`default` is just
a name here). Result is the first member that is available (B5 with `now` and `model`), else null.

**`next`** args `{pool, current, model?}`. Result `{"account": str|null}`. Members and order as
`pick`. Candidates are the members after `current` in order, then the members up to and including
`current`. If `current` is not a member, candidates are all members in order. Result is the first
available candidate, else null. Before that, candidates whose login (as `mark_limited` finds it) equals that of `current`
move behind the others, keeping the order; this also holds for `next_from`.

**`pick_from`** args `{candidates: [names], model?}`. Result `{"account": str|null}`. Every candidate
name is validated first (`INVALID_NAME`); a candidate that is not `default` or an `ok` account
(undiscovered, dangling, unreadable), or that has an invalid spec file or another login than recorded (step 8 of the walk), is never available and is skipped, no error. Result is the first available candidate (B5 with `now` and `model`), else
null; an empty list gives null. Duplicates are not an error.

**`next_from`** args `{candidates, current, model?}`. Result `{"account": str|null}`. Gate as
`pick_from` (unavailable candidates are skipped, also in the final step). An alias group is one account: `pos` is the first candidate that is the same account as
`current` (same name, or members of one alias group). Candidates are those after `pos`, then those
before `pos`, each skipping any that are the same account as `current`, then the candidate at `pos`;
if no candidate matches `current`, all of them in order. Result is the first
available, else null.

**`limits`** args `{name}`. Account gate. Entries of the state file read as `available` reads it (a
file that is missing or not understood has none). Result `{"limits": [...]}` in file order: for each
entry that is an object with a string `window` and a readable `until`: `{"window", "model": <string or
null>, "until": <as stored>, "reason": <string or null>, "updatedBy": <string or null>, "updatedAt":
<string or null>}`. Past entries are included. Read op: nothing is written.

**`available_at`** args `{name, model?}`. Account gate. Entries and the applying rule as `available`.
Result `{"availableAt": <string|null>}`: `null` when no applying entry has `until > now`, else the latest
such `until` as UTC `YYYY-MM-DDTHH:MM:SSZ`, with `.fff` (milliseconds, truncated) added only when the
instant has non-zero milliseconds.

**`limit_from_status_line`** args `{payload}`. Pure; `now` is the case's `now`. Never fails. Result
`{"entries": [...]}`. Look at `payload.rate_limits.five_hour`, then `payload.rate_limits.seven_day`
(`payload` and `rate_limits` must be JSON objects, else no entries). A window gives an entry when it is
an object whose `used_percentage` is a number (not a boolean) of at least 100 and whose `resets_at` is a
number (not a boolean) strictly later than `now` in Unix epoch seconds and whose whole-second part
`floor(resets_at)` is at most 253402300799 (the last second of year 9999). The entry is `{"window":
"five_hour"|"seven_day", "model": null, "until": <floor(resets_at) as UTC YYYY-MM-DDTHH:MM:SSZ>,
"reason": "rate_limit"}`. Entries are in the order five_hour, seven_day. Anything else (strings,
booleans, null, missing keys, a window below 100) gives no entry for that window.

**`limit_from_usage`** args `{usage}`. Pure; `now` is the case's `now`. `usage` is a result of `usage` or
`null`. Result `{"entries": [...]}` in the order `five_hour`, `seven_day`, `seven_day_opus`,
`seven_day_sonnet`, then the rows of `limits` (which may be absent) in their order (REFERENCE.md B5). `null` or `stale: true` gives `[]`.

**`pool_members`** args `{pool}`. Result `{"members": [names]}`: the members of `pick`, in `pick`
order, without availability. Same errors as `pick` (`INVALID_NAME`, `SPEC_FILE_INVALID`).

**`session_of_pid`** args `{name, pid}`. Account gate. Result `{"sessionId": <string|null>}`: the string
`sessionId` of `<config home>/sessions/<pid>.json` if it parses to an object and the string is
non-empty, else `null`. A `pid` that is not an integer of at least 1 gives `null`. No liveness check.

**`os_dirs`** args `{}`. Pure; no account, no fs. Inputs are the case's `env`, `home` and `platform`. Result
`{"config": str, "state": str, "data": str}`. `linux`: `config` from `XDG_CONFIG_HOME`, else `<home>/.config`; `state` from
`XDG_STATE_HOME`, else `<home>/.local/state`; `data` from `XDG_DATA_HOME`, else `<home>/.local/share`. `darwin`: `config` and `state` are
`<home>/Library/Application Support`, `data` is `<home>/.local/share`, the `XDG_*` variables are ignored. `win32`: `config` from `APPDATA`, else `<home>\AppData\Roaming`; `state` from
`LOCALAPPDATA`, else `<home>\AppData\Local`; `data` as `state`. A variable is used only when set (matched by exact name), non-empty
and absolute by the platform's A3 rule (win32: a drive letter, colon, then `/` or `\`); otherwise the fallback
applies. Each base is joined with `claude-code-multi-account` using the platform's `path.join` (lexical, so a
trailing separator, `.` and `..` are resolved) and the result is NFC. Never fails.

**`project_slug`** args `{cwd}`. Pure; no account, no fs. Result `{"slug": str}`: each UTF-16 code unit
of `cwd` that is not `[A-Za-z0-9]` becomes `-`; if the result is longer than 200 characters it is
the first 200 characters, `-`, and the base 36 (lower-case digits) text of `abs(h)` where `h` starts
at 0 and for each UTF-16 code unit `c` of the ORIGINAL `cwd` becomes `(h * 31 + c)` wrapped to a signed
32-bit integer.

**`sessions_for`** args `{name, cwd}`. `INVALID_ENTRY` when `cwd` is not absolute, with path = `cwd`, and null for an empty one. Then the
account gate. `d = <config home>/projects/<project_slug(config_dir_key(cwd))>`. `d` must be a dir by `stat`, else the list is empty (so is a
missing or unreadable one). Entries of `readdir(d)` named `<id>.jsonl` with `<id>` fitting the session id grammar and
`lstat` giving a regular file (not a link) are listed. Result `{"sessions": [{"id", "mtime"}]}`,
`mtime` the file's mtime as UTC with exactly three fractional digits, sorted by mtime descending then
id ascending bytewise.

**`locate_session`** args `{id, accounts?, scan?}` (default true). Read only. `id` must fully match the session id grammar,
else `INVALID_SESSION_ID`. Without `accounts` the account set is `accounts` of `detect`, and empty where that is `CLAUDE_NOT_FOUND`.
A directory that `detect` lists and that cannot be listed is `IO_ERROR`. Spec files are never read. An item of `accounts` is a
reference, or `{"detect": ...}` or `{"at": ...}`, for which the runner gives an account object as in section 4. The set is then what
`select_accounts` gives for the references as `names`, with its errors, and then the objects, each directory once. An object that is no
account is `ACCOUNT_NOT_FOUND` (path null). In each
account `projects` must be a dir by `stat` (else the account has no entry; so if `readdir` fails) and
each `projects/<slug>` must be a dir by `stat`; a slug whose `<id>.jsonl` is a regular file by `lstat`
(not a link, not a dir) gives one entry. Within one account the slugs that are dirs by `lstat` go first, then the others, each bytewise, and one
with the `dev` and `ino` of an earlier one is passed over. Result `{"entries": [...]}`, each
`{"account", "home", "configDir", "slug", "transcriptPath", "mtime", "cwd", "status", "owner", "orgsSeen"}`:

- `account`, `home` and `configDir`: `name` (null for `custom`), `home` and `configDir` of the account object. `slug`: the folder name.
  `transcriptPath`: `join(configDir, "projects", slug, id + ".jsonl")`. `mtime`: as `sessions_for` (UTC, three
  fractional digits).
- `status`: from the records of `live_sessions(account)` whose `sessionId` equals `id`: `live` if any is live,
  else `unknown` if any is unknown, else `dead` if any is dead, else `none`.
- With `scan` false the transcript is not opened, and `cwd`, `owner` and `orgsSeen` are `null`.
- The transcript is read whole (`O_NOFOLLOW`; a read failure is `IO_ERROR`, path = the transcript) and split
  on byte `\n`; the last segment (after the final `\n`, or the whole file when it has none) is never a line.
  A line of more than 65536 bytes (the bytes before its `\n`; a `\r` counts) is skipped. The other lines
  are decoded as strict UTF-8 and parsed as strict JSON (no `NaN`, no trailing commas, no BOM; blank lines
  fail); a line that is not valid UTF-8, not JSON, or not a JSON object is skipped, and the scan goes on.
- `cwd`: the first (in line order) string value of a top-level `cwd` key whose `project_slug` equals `slug`,
  else `null`.
- `owner`: for the last line whose `type` is the string `session-owner`: `{"accountUuid", "organizationUuid"}`,
  each the string value of that key or `null` (absent or not a string); `null` when there is no such line.
- `orgsSeen`: in line order, the string `organizationUuid` of every line whose `type` is the string
  `session-owner` or `credential_org`, each organization once (first occurrence). An empty string is kept.

Entries are sorted by `mtime` descending, then `account` bytewise with null last, then `configDir` bytewise, then `slug` bytewise.

**`sessions_for_all`** args `{cwd}`. `INVALID_ENTRY` for `cwd` as in `sessions_for`, first. No account gate. For the same account set as
`locate_session` without `accounts`, the `sessions_for(account, cwd)` listing. Result
`{"sessions": [{"account", "home", "configDir", "slug", "id", "transcriptPath", "mtime"}]}`, `slug` and `transcriptPath` as in
`locate_session`, sorted by `mtime` descending, then `account` bytewise with null last, then `configDir`, `slug` and `id`, bytewise. A
folder with the `dev` and `ino` of one that is listed already is not listed again. The accounts are taken in the order of `accounts` of
`detect`, but the one with the `key` of `current` first.

**`all_sessions`** args `{}`. Read only. REFERENCE.md B4. Result `{"sessions": [...], "unread": [str...]}`, the entries and their order as in
`sessions_for_all`. No error for what cannot be read, and none for a machine where Claude Code has not been used. For each account in the
order just given, `stat` of `projects`: ENOENT or ENOTDIR with nothing there by `lstat` is passed over, another failure goes into `unread`, and
so does a failure of `readdir` other than ENOENT and ENOTDIR. A non-dir, and a dir with the `dev` and `ino` of a `projects` already read, are
passed over. Then its entries, those that are dirs by `lstat` first, then the others, each bytewise, by the same rules, with the `dev` and `ino`
of the entries already read (not those of `projects`). In each of these
dirs, `lstat` of every `<id>.jsonl` with a valid id: a regular file is an entry, a failure other than ENOENT goes into `unread`.

**`find_session`** args `{id, lastOn?, on?, logins?}` (`logins` default true). `on` is a reference, or `{detect}` or `{at}` for an account object as in `locate_session`; when that
gives no account the runner passes that on (null), and the error is `ACCOUNT_NOT_FOUND`. REFERENCE.md B4. Result null, or `{"id": str, "account": Account, "session": Entry,
"status": str, "others": [{"account", "session"}...], "unread": [{"path": str, "code": str}...]}`, with `Account` as in `detect` and `Entry` as `locate_session` with `scan` false
gives it, except that `session.cwd` of the result itself (not in `others`) is that of `scan` true, and null when the transcript cannot be read.
`INVALID_ENTRY` (path null) when `lastOn` is not empty and not absolute, also with an account in front of the id, and when there is an account in front and `on` is given and not empty. `unread` has, sorted bytewise and once each: the paths of the
warnings `LISTING_FAILED` and `CONFIG_DIR_MISSING` of `detect` (the latter not when the state of that directory is `gone`), `configDir` of the entries of
`unavailable` that are not `gone`, `<configDir>/projects` when `readdir` of it fails with anything but ENOENT and ENOTDIR, and
`<configDir>/projects/<slug>` when `lstat` of `<slug>/<id>.jsonl` in it does. When one of the two fails with ENOENT or ENOTDIR, the path is
in it when it is a link and the rule for `state` of `account_at` gives `unreadable` for it. `code` is `ACCOUNT_UNAVAILABLE` for one of `unavailable`, that of the warning, or `IO_ERROR`, and the first of
`ACCOUNT_UNAVAILABLE`, `CONFIG_DIR_MISSING`, `LISTING_FAILED`, `IO_ERROR`, `CONFIG_DIR_REDIRECTED` when a path has several. When no account has the session and none is bound:
`IO_ERROR` (path = the first with another code than `CONFIG_DIR_REDIRECTED`), else `CONFIG_DIR_REDIRECTED` (path = the first, and its `target`), else null. `REFERENCE_AMBIGUOUS` and `SESSION_NOT_FOUND` have path null.
`status`: `live` when `session.status` of the result or of one of `others` is `live`; else `unknown` when one is `unknown`, or when for one of these
accounts `readdir` of `sessions` fails other than with ENOENT or ENOTDIR or a record cannot be read (`handover_session`, step 5); else `dead` when one is; else `none`.
An account to which `CONFIG_DIR_REDIRECTED` applies is not searched, whatever `logins` is, and adds nothing to `unread` but this: `<configDir>/settings.json`, unless the
value is an absolute path that has the `config_dir_key`, or by `stat` the `dev` and `ino`, of the `configDir` of an account that is searched. When it is that of `lastOn`, and
`lastOn` is not passed over, the error is `CONFIG_DIR_REDIRECTED` (path = that file, `target` = the value when it is a string). When no account in front or in `on` has the session, the error is that one, for the first in front to
which it applies; else `IO_ERROR` (path = the first path in the first in front that has one); else `SESSION_NOT_FOUND`.

**`account_of_process`** args `{pid, logins?}` (default true). REFERENCE.md B3. Result `{"account": Account|null, "sessionId": str|null, "record": object|null, "recordedIn": Account|null,
"reason": str|null}`, with `reason` null exactly when `account` is not. `recordedIn` is as in `accounts` of `detect` in the environment that was used.
The environment of the process is `processes[pid].env`. With it, `overriddenBy` has `CLAUDE_SECURESTORAGE_CONFIG_DIR` (in its place in the order of
`env`) when the settings have that variable and it applies, or when they do not and the process has it with a value that is not absolute or
whose `config_dir_key` differs from that of `configDir`, empty meaning `join(home, ".claude")`. The reasons `redirected` and `unreadable` (a `settings.json` that is
there, so `stat` fails other than with ENOENT or ENOTDIR, or succeeds, and that cannot be read) do not depend on `logins`.

**`account_of_hook`** args `{payload, logins?}` (default true). REFERENCE.md B3. `payload` is any JSON value. Result `{"account": Account|null, "reason": str|null}`, with `state` in
the account as in `account_at`. The environment of the caller is `env` of the case. `overriddenBy` is null when it is not known.

**`plan_move`** args `{ref, to}`. Read only (no `fs` dump). `ref` is a string `<account>:<session-id>`. Checks in order:
`INVALID_SESSION_REF` (as `parse_session_ref`); the account gate for the ref's account, then for `to`; `SAME_ACCOUNT`
(as `handover_session`, step 3); `CONFIG_DIR_REDIRECTED` (path, and `target` when it is a string) when that warning applies to `to`; `IO_ERROR` and `DESTINATION_BLOCKED` of its steps 3a and 3b; `SESSION_NOT_FOUND` when `locate_session` has no entry for the id whose `account` is the
representative of the ref's account (the ref may name any member of an alias group), entries behind a link not counted, but first
`SOURCE_BLOCKED` and `IO_ERROR` of `handover_session`, step 4; then `DESTINATION_BLOCKED` of its step 6, unless its step 5a would give
`SESSION_EXISTS`; then, with `targetHolds` `prefix`, `IO_ERROR` for the first dir in an existing location that cannot be listed, as in
`handover_session`. It never fails on liveness, `SESSION_DIVERGED` or `SESSION_EXISTS`. The source is the first (newest) such entry. Result `{"sourceStatus", "targetStatus", "targetHolds", "loginsDiffer", "crossesOrg", "reason", "from", "to", "resume"}`:

- `sourceStatus`: the source entry's `status`, but `unknown` instead of `dead` or `none` when `readdir` of `sessions` fails other than
  with ENOENT or ENOTDIR or a record cannot be read (`handover_session`, step 5).
- `targetStatus`: B3 status of the session id in `to`: among the `live_sessions(to)` records (no account gate beyond the
  one already done) with `sessionId == id`, `live` if any is live, else `unknown` if any is, else `dead` if any is, else
  `none` (the aggregation `locate_session` uses for `status`), with the same exception as `sourceStatus`. Never fails.
- `targetHolds`: from the `handover_session` survey of the ref's account (source) and `to` (destination), with its
  locations and slug rules: `none` when the destination holds no location of the id; `other` when step 5a would give
  `SESSION_EXISTS`; else compare, for each
  source slug in bytewise order whose `projects/<slug>/<id>.jsonl` is a regular file in both (by `lstat`), the destination
  transcript with the source one: the first one that is not a byte prefix gives `diverged` (comparison stops there); if
  every pair is, and there is at least one pair, `prefix`; with no pair, `other`. A transcript that cannot be read is
  `IO_ERROR`. `prefix` means a fast-forward would replace the copy, liveness aside.
- `loginsDiffer`: `"unknown"` when the source `owner` is not a known login (`login` above) or `login(to)` is null; else
  `true` when either id differs and `false` when both are equal.
- `crossesOrg`, `reason`, `from`, `to`: `crosses` and the other three of `organizations_of` below for the source entry and `to`.
- `resume`: `{"cwd": <entry cwd or null>, "args": ["--resume", <id>]}` with `"--allow-account-switch"` appended unless
  `loginsDiffer` is `false`.

**`organizations_of`** args `{ref, to}`, or `{ref, detect}` or `{ref, at}` for an account object (section 5, as for the ops that take
`name`). REFERENCE.md B8. The runner calls `find_session` with `id` = `ref` and without logins, and gives its `session` to the library
with the account. Result `{"ask": bool, "crosses": true|false|"unknown", "reason": str|null, "from": [Org...], "to": Org|null, "resume": {"cwd", "args"}|null}`, `Org`: `{"uuid": str, "name": str|null}`.
With `known` = `owner.organizationUuid` when there is an `owner`, then `orgsSeen`, of these only the ones
that match `^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`; `partial` when a scanned line of type `session-owner` or `credential_org` has no `organizationUuid` that
matches, when the last segment, without a newline and of at most 65536 bytes, is an object of one of these types, or when a segment of at most 65536 bytes, the last one
too, is not strict UTF-8 JSON and contains the bytes `session-owner` or `credential_org`; `t` = `identity(account).organizationUuid` when it matches; and `replaced`
when `overriddenBy` of the account, as the account object of `detect` has it, is not empty, or `settings.json` in its `configDir` is
there (`stat` fails other than with ENOENT or ENOTDIR, or succeeds) and cannot be read, or `CONFIG_DIR_REDIRECTED` applies to it:
`same` is that `session.configDir` and `configDir` of the account have one `config_dir_key`, or by `stat` one `dev` and `ino`, or that `CONFIG_DIR_REDIRECTED` applies to the account with an
absolute target of which that is so. `source` is `replaced` for `session.configDir`, and false when `same`.
`crosses` is `"unknown"` when `t` is null or `known` is empty; else `true` when any of `known` differs from `t`; else `"unknown"` when
`replaced`, `source` or `partial`; else `false`. `reason` is the first that fits: `account_unknown` (`t` is null), `account_login_replaced` (`replaced`), null when `crosses` is `true`,
`session_login_replaced` (`source`), `session_unknown` (`crosses` is `"unknown"`), null. `ask` is `crosses` other than `false`, but when `same` it is that `t` is not null and `known` is not empty and does not have `t`, and that `agreed` is false.
`agreed` (only when `same`): of the records that `hops_of` reads, the last by file name whose `to.sessionId` is the id and whose `to` is the account (`to.home` is its `home`, or there is
no `to.home` and no `home` and `to.account` is in its `aliases`) has a `to.organizationUuid` that matches, and in `to` the pair `accountUuid`, `organizationUuid` that `identity(account)` has, where an id that does not match is null, and
both of the account are null when `replaced`; and each of `known` is `to.organizationUuid` or `from.organizationUuid` of it. False when there is none, or when listing or reading any record fails.
`resume` is null when not `same`, or when `CONFIG_DIR_REDIRECTED` applies to the account and its target is not `session.configDir`, else as in `plan_move`, with the flag only when `ask`, or `agreed`, or `reason` is null.
`from` is `known` without repetitions, those that differ from `t` (when it is not null) first. `to` is `t`, and null when `replaced`. `name` is the first `organizationName` that is not blank among the
identities with that `organizationUuid`, of the account, then `current`, `default` and `accounts` of `detect`. The transcript is read
again: `IO_ERROR` (path = the transcript) when that fails.

**`move_session`** args `{ref, to, force?}`. Write op. The checks of `plan_move` in the same order, then (a clock is needed: the time is
read here) `handover_session(id, <ref account>, to, {fastForward: true, force})` with all its errors (`SESSION_LIVE`,
`DESTINATION_BLOCKED`, `SESSION_DIVERGED`, `SESSION_EXISTS`, ...), then the hop record. `<state>` is `os_dirs().state`.
The directory `<state>/hops` is created, if missing, with mode `0700`, and so are its missing parents that are the state
directory itself or lie strictly inside `home`; a missing parent elsewhere is not created, so `mkdir` fails with `IO_ERROR`.
An existing directory is left as it is. The record file is `<state>/hops/<YYYYMMDDTHHMMSSZ>-<n>.json`, with the
stamp from `now` (UTC, whole seconds) and `n` the smallest integer from 1 whose file name cannot be created exclusively
(`CREAT_EXCL`, mode `0600`; any entry of that name, a directory included, makes `EEXIST` and moves on). Any other failure
is `IO_ERROR`, after the copy was made (nothing is rolled back). The bytes written are the compact JSON of the record (no
spaces; Python `separators=(",", ":")`, `ensure_ascii=False`) followed by one `\n`, with this key order:
`version`, `via`, `at`, `from`, `to`, and inside each of `from` and `to`: `account`, `sessionId`, `accountUuid`,
`organizationUuid`, and for a managed home `home`, its id, last. `version` is `1`, `via` is `"switch"`, `at` is `now` as `YYYY-MM-DDTHH:MM:SSZ`. `from.account` is the
`account` of the source entry (the representative of the ref's alias group), `from.accountUuid` and
`from.organizationUuid` the source `owner`'s (null when no owner or not a string); `to.account` is the representative of
`to`'s group, `to.accountUuid` and `to.organizationUuid` are `identity(to).accountUuid` and `.organizationUuid` (null when unknown, and both null when `replaced`
of `organizations_of` is true for `to`);
both `sessionId` are the ref's id. Result `{"hop": <the record as written>, "copied", "skipped", "resume"}`: `copied` and
`skipped`, and `kept` when there is one, are the `handover_session` result, `resume` is the plan's. Cases check the hop file through `expectFs`
(`content` for the exact bytes, `contentJson` for the value) and the directories' `mode`.

**`hops_of`** args `{ref}`. Read only. `INVALID_SESSION_REF` for a bad ref; no account gate. Lists the entries of
`<state>/hops` (`ENOENT` or `ENOTDIR` on the listing is an empty result; another failure is `IO_ERROR`) whose names fully
match `[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json`, in bytewise order of the name. Each is read whole (not `O_NOFOLLOW`; `ENOENT` skips
it, another failure is `IO_ERROR`, path = the file) and must be strict UTF-8 JSON (no BOM), an object, with `version`
the number `1`, and `from` and `to` objects whose `account` and `sessionId` are strings; anything else is skipped.
Result `{"hops": [...]}`: the records, in that order, whose `from` or `to` is the ref's session, each the parsed object verbatim (unknown keys
kept) plus `"file": <name>`. A side is the ref's session when `sessionId` is equal and the account is the same: a side with a valid `home`
goes by the first name that this home has now, or its id when it has none, and a side without one by `account`. A name of a managed home, in
a record or in the ref, counts as the first name of that home, so every alias matches. A name that follows `~/.claude` in a record, a name of
a plain account, `default`, and an account that is gone are compared as given.

**`ancestors`** args `{ref}`. Read only; errors as `hops_of`, plus `IO_ERROR` for a transcript that cannot be read. Result
`{"entries": [{"account", "sessionId", "via", "found"}]}`, oldest first, the last entry being the ref. Valid hop records are
read as `hops_of` does. For each pair `(account, sessionId)` the hops into it are those whose `to` is the pair, with the accounts of records and ref taken as in `hops_of`, kept in
file name order. A walk state is the pair plus a `bound`: the file name of the hop through which the walk reached the
pair, or none (the ref itself, and any pair reached through `derived-from`). The hop parent of a state is the `from` pair
of the last hop (by file name) into the pair whose file name sorts strictly before the `bound` (any hop when there is no
bound); the new state's bound is that hop's file name. A pair is looked up with `locate_session` entries, without those behind a link, whose `account` equals the pair's account (another name of a plain account than its representative finds nothing); an id that fails the session id grammar finds nothing. Starting at the ref,
repeat at most 1000 times: the parent of the current state is the hop parent with link `via` `"switch"`; if there is none,
the first element of `sessions`, in the first line of type `derived-from` (line rules of `locate_session`; the line
counts even when it yields no parent) of the newest entry's transcript, that is an object with a string `id` that fits the
session id grammar and differs from the current id, with link `via` its string `via` (else null), in the current pair's
account (the new state has no bound). No parent, or a parent state (pair and bound) already seen (the ref's state
included): stop. So a round trip a to b to a is walked back through both hops and then into a's own lineage, and the
same pair can appear more than once. Otherwise the parent is added, and the current
entry's `via` is the link's `via`. If the added parent has no entries, stop. The oldest entry has `via` null, and its
`found` is whether it has entries (so false when it is a parent that was not found, or the ref itself without any
transcript); every other entry has `found` true.

**`spec_file`** args `{name}`. Account gate. Result: the spec file object verbatim if valid (A3 rules
as in `discover`), `null` if absent, else error `SPEC_FILE_INVALID` (path = the file).

**`update_spec_file`** args `{name, patch}`. Write op. Account gate. `patch` not an object:
`INVALID_ENTRY`. Under the lock on `<config home>/.claude-code-multi-account.json` (section 4): read it (absent:
`{"version": 1}`; invalid: `SPEC_FILE_INVALID`, path = the file, nothing written); copy it, then for each
key of `patch`: a null value deletes the key, any other value sets it; if the result fails the spec file
validity rules (version number 1, `priority`, `directories` entries, depth 100) it is `INVALID_ENTRY`
(path null, nothing written, lock released). Write it atomically (one hop through a link). Result: the
new object. For `default`, when `lstat(<config home>)` is ENOENT and `default` is listed (`discover`), the config home is created first with
mode `0700`, and removed again when nothing was written. The same holds for `claim`, `unclaim`, `mark_limited` and `clear_limited`.

**`claim`** args `{name, dir}`. Write op. Account gate. `dir` must be absolute or start with `~/` (on
win32 also `~\`), else `INVALID_ENTRY`; `e` = its expansion (`~/` against home, then normalised). Stored form:
`~/` if `e` is `home`, `~/<rest>` (with `/` separators) if `e` is below `home` (case-folded when
`caseInsensitive`), else `e`. Checks in order: for each other account that is the representative of an
alias group other than this account's group, in order `default` then names, with state `ok`: an invalid spec
file is `SPEC_FILE_INVALID`; an entry that is the same directory as `e` is `CLAIM_CONFLICT` (path = `e`).
"Same directory": `stat` of both succeeds and the `(dev, ino)` are equal; if either `stat` fails, the
normalised paths are equal (with `fold` when `caseInsensitive`). Then under the lock: read the
account's file (absent: `{"version": 1}`, invalid: `SPEC_FILE_INVALID`); if an existing entry is the same
directory as `e` nothing is written (the file is not created either), else the stored form is appended to
`directories` (created if missing) and the file is written; a result that fails validation is `INVALID_ENTRY`.
Result `{"directories": [...]}`: the list afterwards (`[]` if there is no file).

**`unclaim`** args `{name, dir}`. Write op. Account gate; `dir` as `claim`. Under the lock, read the
file (absent: no write, `{"directories": []}`; invalid: `SPEC_FILE_INVALID`). Remove every entry that is
the same directory as `e`; write only if something was removed. Result `{"directories": [...]}`: the
list afterwards.

**`slot`** args `{}`. Result `{"state": "unmanaged"|"managed"|"broken"|"unsupported", "name":
str|null, "home": str|null}` (`name` only for `managed`, and `home`, the id, only for a managed home). Let `L = join(home,".claude")`, `J = join(home,".claude.json")`.

1. `unsupported` if `platform` is `darwin`; or `win32` and Credential Manager is in use (rule in
   `credential_locations`, global config read from `J`, one hop, via `stat`); or `win32` and
   `options.canCreateSymlinks` is false. This beats everything below.
2. `lstat(L)` fails with ENOENT or ENOTDIR: `unmanaged`; any other failure: `broken`. `L` is a dir
   (not a link): `unmanaged`.
3. `L` is a symlink or junction: `t = normalize(target resolved against home if relative)`. It must be the path of a managed home (it ends in
   `claude-code-multi-account/homes/h.<id>`), whose `name` is its first alias or else its id, or
   equal `join(home, ".claude-" + name)` for a grammar-valid `name` other than `default` (reserved
   names are fine), and `stat(t)` must give a dir (a link to a dir, a relocated account, is fine;
   missing or a non-dir is `broken`). `lstat(J)` must be a `symlink` (not junction; missing is `broken`)
   whose resolved target equals `join(t, ".claude.json")`. `lstat` of that target: missing is fine (a
   dangling link, Claude Code creates the file through it), a regular `file` is fine, anything else
   (a link, a dir) is `broken`. If `t/.credentials.json` exists (`lstat` ok) it must not be a link. All
   hold: `managed` with `name`, else `broken`.
4. Anything else (`L` a file, fifo...): `broken`.

**`adopt`** args `{name, force?, exemptPids?}` (`exemptPids`: array of integers, default empty). Write op. Checks in order: slot `unsupported` gives
`SLOT_UNSUPPORTED`; `INVALID_NAME` (grammar, and `default`); `RESERVED_NAME`; slot state not
`unmanaged` gives `SLOT_STATE`; `ACCOUNT_EXISTS` as in `create`; `SLOT_CONFLICT` if `J` exists (`lstat`) and `L/.claude.json` exists (path =
`L/.claude.json`); `SLOT_TARGET_INVALID` if `J` exists and is not a regular file (path `J`), or `J`
is absent and `L/.claude.json` exists and is not a regular file (path that file), or
`L/.credentials.json` is a link (path that file). Lock: `mkdir join(home, ".claude-slot.lock")` with
the stale rule of section 4 (`LOCK_BUSY`). Under it: `live_sessions("default")` blocks per section 4
(`SESSION_LIVE`, lock released). When a later step fails, the earlier ones are undone, as REFERENCE.md B7 says.
Then, with `A` the new managed home `<data>/homes/h.0123456789ab` (as in `create`, with no spec file written): if `L` exists `rename(L,
A)`, else `mkdir(A, 0700)`; if `J` exists `rename(J, A/.claude.json)`; the alias `name` as in `create`; `symlink(A, L, dir)`;
`symlink(A/.claude.json, J, file)` (absolute targets). Then `rmdir` the lock. Result: the recomputed
`slot()`.

**`activate`** args `{name, force?, exemptPids?}` (as `adopt`). Write op. Checks in order: `SLOT_UNSUPPORTED`; `INVALID_NAME`
(grammar, and `default`); the account gate for the target (`ACCOUNT_NOT_FOUND` path = its path,
`ACCOUNT_UNAVAILABLE`); slot state not `managed` gives `SLOT_STATE`; `SLOT_TARGET_INVALID` if the
target directory `A` (the managed home itself, or the canonical path of a plain account) has a `.credentials.json` that is a link or a `.claude.json` that exists and is not a regular file (path
that file). Lock as `adopt`. Under it: the current slot account's (`slot().name`) `live_sessions`
block per section 4 (`SESSION_LIVE`, lock released). Then `symlink(A/.claude.json, J.tmp.<pid>.<hex>,
file)` and `rename` over `J`; then on linux and darwin `symlink(A, L.tmp.<pid>.<hex>, dir)` and `rename`
over `L` (temp names in `home`), on win32 `rmdir(L)` (removes the junction) and `symlink(A, L, dir)`.
When the second link cannot be replaced, the first is put back (REFERENCE.md B7).
Then `rmdir` the lock. Result: the recomputed `slot()`. Activating the name already in the slot is a
normal success.

## 6. Error codes

Spec codes (REFERENCE.md A4 table): `INVALID_NAME`, `RESERVED_NAME`, `ACCOUNT_NOT_FOUND`, `ACCOUNT_UNAVAILABLE`, `CLAUDE_NOT_FOUND`,
`CWD_UNAVAILABLE`, `ACCOUNT_EXISTS`, `ENV_CONFLICT`, `MARKER_INVALID`, `CLAIM_CONFLICT`, `SPEC_FILE_INVALID`, `INVALID_SESSION_ID`,
`SAME_ACCOUNT`, `SESSION_NOT_FOUND`, `SESSION_LIVE`, `SESSION_EXISTS`, `STATE_FILE_INVALID`, `INVALID_ENTRY`, `SLOT_UNSUPPORTED`,
`SLOT_STATE`, `SLOT_CONFLICT`, `SLOT_TARGET_INVALID`, `DESTINATION_BLOCKED`, `SESSION_DIVERGED`, `INVALID_SESSION_REF`,
`REFERENCE_AMBIGUOUS`, `ALIAS_CONFLICT`, `HOME_NOT_MANAGED`, `LAST_ALIAS`, `ALIAS_IN_USE`, `LOGIN_MISMATCH`, `LOGIN_UNKNOWN`,
`LOCK_BUSY`, `IO_ERROR`. Warning codes: `LOGIN_MISMATCH`, `LOGIN_UNKNOWN`, `EMPTY_ENV`, `ENV_NOT_APPLIED`, `NON_CANONICAL_CONFIG_DIR`,
`NOT_A_DIRECTORY`, `MARKER_IGNORED_IN_REPO`, `CANDIDATE_UNAVAILABLE`, `RESERVED_NAME`, `NAME_NOT_USABLE`, `CONFIG_DIR_REDIRECTED`,
`CONFIG_DIR_MISSING`, `LISTING_FAILED`, `DEFAULT_UNUSED`, `MARKER_UNKNOWN`.
