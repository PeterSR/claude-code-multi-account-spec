# TypeScript library for several Claude Code accounts

Some people have two Claude Code accounts on one machine, `~/.claude` and `~/.claude-work`. This package finds them, starts
Claude Code as the right one, and finds the sessions of all of them. With one account the same code works, and nothing has to be
set up.

```sh
npm install claude-code-multi-account-core
```

Node.js 22 or newer, ES modules, no dependencies.

## The three usual jobs

### List the accounts

<!-- example: list -->
```ts
import { detect, fromProcess } from "claude-code-multi-account-core";

const { accounts, unavailable } = await detect(fromProcess()); // CLAUDE_NOT_FOUND: Claude Code has not been used here
for (const account of accounts) console.log(account.label, account.configDir);
for (const other of unavailable) console.log(other.label, "is", other.state);
```

Show `label` to people. `unavailable` has the others: `unreadable`, such as one on a drive that is not mounted, `gone`, a link that
is left of a deleted account, or `conflict`.
`complete` is false when something may be missing. Show both, or the user looks for sessions that you left out.

### Start Claude Code

As the account that applies in this directory:

<!-- example: start-here -->
```ts
import { spawn } from "node:child_process";
import { applyEnv, fromProcess, launchEnv } from "claude-code-multi-account-core";

const launch = await launchEnv(fromProcess()); // after an error do not start it: it would run on the wrong account
spawn("claude", { env: applyEnv(process.env, launch), stdio: "inherit" });
```

Show `launch.warnings` to the user. One can say, for example, that an account could not be read and may
have claimed this directory.

As the account that the user chose:

<!-- example: start-chosen -->
```ts
import { spawn } from "node:child_process";
import { applyEnv, fromProcess, selectAccounts } from "claude-code-multi-account-core";

const account = (await selectAccounts(fromProcess(), ["work"]))[0]!; // ACCOUNT_NOT_FOUND: there is no such account
if (account.overriddenBy?.length) console.log("another login is used, because of", account.overriddenBy); // such as ANTHROPIC_API_KEY
spawn("claude", { env: applyEnv(process.env, account.launchEnv), stdio: "inherit" });
```

Always apply the whole change with `applyEnv`. Do not set `CLAUDE_CONFIG_DIR` yourself: for `~/.claude` it has to be unset, or
Claude Code looks signed out.

### Find the sessions of all accounts

<!-- example: sessions -->
```ts
import { readFile } from "node:fs/promises";
import { allSessions, fromProcess } from "claude-code-multi-account-core";

const { sessions, unread } = await allSessions(fromProcess());
for (const session of sessions) { // newest first
  const lines = (await readFile(session.transcriptPath, "utf8")).trimEnd().split("\n");
  console.log(session.account ?? session.configDir, session.id, lines.length);
}
for (const path of unread) console.log("there may be more sessions in", path);
```

`sessionsForAll(inputs, process.cwd())` gives those of one project, and `locateSession(inputs, id)` finds one by its id. `account` is
null for a directory without a name.

## Which function do I want?

| You want to | Use |
|---|---|
| Know every account on this machine | `detect` |
| Know which account this program runs on | `detect`, field `current` |
| Get the accounts that have a name, or those that the user named | `selectAccounts` |
| Start Claude Code in this directory | `launchEnv`, `applyEnv` |
| Get an account back from a path that you stored | `accountAt` |
| Know which account a transcript belongs to | `accountOfFile` |
| List sessions | `allSessions`, `sessionsForAll` |
| Find a session by its id, and go on with it | `findSession` |
| See every copy of a session, with who had it | `locateSession` |
| Know whether another organization would get to read it | `organizationsOf` |
| Know which account a running Claude Code works on | `accountOfProcess` |
| See how much is used | `usage` |
| Remember a limit, and pick another account | `markLimited`, `nextFrom` |
| Go on with a session on another account | `planMove`, `moveSession` |
| Make an account, or tie a directory to one | `create`, `claim` |

`detect` is for everything on the machine. `selectAccounts` is for accounts with a name.
[PARITY.md](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/PARITY.md) lists every function, and the
[reference](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/docs/REFERENCE.md#find-an-operation) says exactly
what each one does.

## Recipes

These leave out the imports, and `inputs` is `fromProcess()`. Look once, then decide. Do not keep a result while you wait for
something: the user can switch accounts meanwhile.

### Show the usage of all accounts

<!-- example: usage -->
```ts
for (const account of (await detect(inputs)).accounts) {
  const used = await usage(inputs, account); // null when nobody knows
  const percent = used?.windows["five_hour"]?.utilization;
  if (used && percent != null) console.log(account.label, percent, "percent, old:", used.stale);
  else console.log(account.label, "unknown");
}
```

Run all of it again for each poll, so that new accounts show up. The library asks no server. It gives what Claude Code or another
tool wrote down last. A tool that has newer numbers shares them with `publishUsage`. Two accounts with the same `login` share one
limit, so do not add them up.

### A status line or a hook

<!-- example: status-line -->
```ts
const { current } = await detect(inputs, { logins: false });
if (current) console.log(current.label);
```

`logins: false` skips the files that say who is signed in. Use it for whatever runs often. `login` and `overriddenBy` are null then.

### Store something about an account

To remember which account the user chose, store its `configDir`, and get the account back with `accountAt`. Never store `launchEnv`: the right
one can change. To group data that belongs to the directory, such as sessions or a cache, use the `key`. Do not start an account by
its `key`: that is the real path, and on macOS the login belongs to the path as it is written. Use the `login` for what belongs to
the person, such as limits.

<!-- example: store -->
```ts
const stored = (await selectAccounts(inputs)).at(-1)?.configDir; // write this to your settings

// later, in another run
if (stored) {
  const account = await accountAt(inputs, stored);
  console.log(account.label, account.state, account.configDir); // start it with account.launchEnv
}
```

`state` is `ok`, `gone` or `unreadable`. `gone` is normal for `default` and for an account that has not been used yet. Else the directory was
deleted, so pass over it. `unreadable` means that nobody can tell now, for example because a drive is not mounted: stop, and keep what
you stored.

### Go on with a session

`findSession` looks in every account. Give it the `configDir` that the session last ran on as `lastOn` when you stored it.

<!-- example: resume -->
```ts
import { spawn } from "node:child_process";
import { stat } from "node:fs/promises";
import { applyEnv, findSession, fromProcess } from "claude-code-multi-account-core";

const id = "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10";
// an error also when the account that it last ran on cannot be read now: do not take another one
const found = await findSession(fromProcess(), id);
if (found) {
  console.log(found.account.label, found.others.length);
  const dir = found.session.cwd; // Claude Code finds the session only from there
  if (found.status === "live" || found.status === "unknown") {
    console.log("it is running already, or may be: ask the user first");
  } else if (dir !== null && (await stat(dir).then((info) => info.isDirectory(), () => false))) {
    spawn("claude", ["--resume", id], { cwd: dir, env: applyEnv(process.env, found.account.launchEnv), stdio: "inherit" });
  } else console.log("its directory is not known or not there any more:", dir);
} else console.log("no account has it");
```

`found.status` is about every account that has the session. That of `found.session` is about this one only, and a session that was started
before `~/.claude` was switched can run in another one.

An account whose settings send its sessions elsewhere is never the answer
([Accounts that send their sessions elsewhere](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/docs/REFERENCE.md#accounts-that-send-their-sessions-elsewhere)).

To go on with it on another account, ask the user first unless `organizationsOf(inputs, found.session, account)` has `crosses` false: the
admins of the other organization can read it then. `from` and `to` have the names to ask with. Then
[move it there](#go-on-with-a-session-on-another-account), since that account does not have it yet. That needs an account with a `name`. For
one without, there is no move. Until the first message there, Claude Code refuses to resume it without `--allow-account-switch`.
`resume.args` of the move has that.

`accountOfProcess(inputs, pid)` says on which account a running Claude Code works. It is null when that cannot be told. On macOS and
Windows it can be wrong after a link was changed, and while `~/.claude` is a link it answers only for sessions on the account that the
link leads to now
([What is not seen](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/docs/REFERENCE.md#what-is-not-seen)).

### Put files of your own in every account

For a tool that installs a skill or a command. It leaves out `custom` accounts, which are directories that the user keeps somewhere
else. On a new machine it takes the place where Claude Code will look.

<!-- example: own-files -->
```ts
async function dirsForOwnFiles(): Promise<string[]> {
  try {
    const { accounts } = await detect(inputs, { logins: false });
    return accounts.filter((account) => account.kind !== "custom").map((account) => account.configDir);
  } catch (error) {
    if (!(error instanceof MultiAccountError) || error.code !== "CLAUDE_NOT_FOUND") throw error;
    return [canonicalPath(inputs.home, "default", inputs.platform)];
  }
}
console.log((await dirsForOwnFiles()).join(" "));
```

[SPEC.md, section 10](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/SPEC.md#10-what-a-tool-must-never-do) lists
the files that a tool must not copy between accounts.

### React to a limit

A status line gets the limits from Claude Code. Write them down, and every tool on the machine knows:

<!-- example: limit-record -->
```ts
const reached = limitFromStatusLine(JSON.parse(await text(process.stdin)), new Date()); // text is from node:stream/consumers
if (reached.length > 0) { // most of the time there is none, and nothing is read
  const { current } = await detect(inputs);
  // with an API key, or the login of another directory, it is not the limit of this login
  const elsewhere = inputs.env["CLAUDE_SECURESTORAGE_CONFIG_DIR"] !== undefined;
  if (current && !elsewhere && !current.overriddenBy?.length) {
    for (const limit of reached) {
      await markLimited(inputs, current, { ...limit, updatedBy: "my-tool" });
      console.log(current.label, "is limited until", limit.until.slice(0, 4));
    }
  }
}
```

Then find another account that has no limit now:

<!-- example: limit-next -->
```ts
const names = (await selectAccounts(inputs, null, { logins: false })).map((account) => account.name);
const other = await nextFrom(inputs, names, "default", new Date());
console.log(other ? `go on with ${other}` : "every account has a limit");
```

With one account that is not limited, the answer is that account.

### Go on with a session on another account

<!-- example: move -->
```ts
const session = "default:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10";
const plan = await planMove(inputs, session, "work"); // changes nothing
if (plan.crossesOrg !== false) throw new Error("ask the user: the admins of the other organization can read it");
const { resume } = await moveSession(inputs, session, "work"); // SESSION_LIVE: it still runs
const account = (await selectAccounts(inputs, ["work"]))[0]!;
spawn("claude", resume.args, { cwd: resume.cwd ?? undefined, env: applyEnv(process.env, account.launchEnv), stdio: "inherit" });
```

The original stays where it was.

## Only in TypeScript

- **Everything that looks at the disk returns a promise.** `fromProcess` and `applyEnv` do not.
- **Errors** are `MultiAccountError`, with a `code` such as `ACCOUNT_NOT_FOUND`.
- **Tests.** `fromProcess({ home, cwd, env })` replaces parts of the inputs, so that your test does not see the accounts of the person
  who runs it. `FakeFs` is a file system in memory.

[MIT](LICENSE)
