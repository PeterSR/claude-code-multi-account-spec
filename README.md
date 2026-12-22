# Claude Code multi account spec

A small standard, with Go, TypeScript and Python libraries, that lets any tool built around Claude
Code work with more than one account.

Plenty of people have two: one from work and one of their own. Claude Code supports this through
`CLAUDE_CONFIG_DIR`, where each config directory is its own login with its own history. But it
gives those directories no names, no way to list them and no way to say which one a project should
use. So most tools read `~/.claude` and miss everything else, and the ones that handle several
accounts each do it in their own way.

This project provides the missing part, so you don't have to design it yourself:

- **One place to look.** Account `work` is `~/.claude-work`. No registry, no setup step, and
  directories people already have under that name count as they are.
- **Names you can change.** An account can have a fixed directory of its own and several names that lead to it, so
  renaming one never moves its data or signs anyone out.
- **One answer to "which account?"** A directory can belong to an account, and every tool that
  uses the spec gives the same answer for it.
- **The awkward parts done.** Finding a session in any account, knowing which account has usage
  left, and moving a conversation from one account to another without losing work.

Logins are never copied or rewritten, and the libraries make no network requests.

## Add it to your project

```sh
npm install claude-code-multi-account-core
go get github.com/PeterSR/claude-code-multi-account-spec/go@v0.4.0
pip install claude-code-multi-account-core   # import claude_code_multi_account
```

The examples are TypeScript. The Go and Python libraries have the same operations.

**If your tool starts Claude Code**, ask which account applies and use the environment you get back:

```ts
import { spawn } from "node:child_process";
import { fromProcess, resolve } from "claude-code-multi-account-core";

const { launchEnv } = await resolve(fromProcess());
if (!launchEnv) throw new Error("this directory names a pool of accounts, not one account");

const env = { ...process.env, ...launchEnv.set };
for (const key of launchEnv.unset) delete env[key];
spawn("claude", { env, stdio: "inherit" });
```

Someone with one account sees no difference. Someone with two gets the right one.

**If your tool reads Claude Code's files**, go through every account instead of only `~/.claude`:

```ts
import { fromProcess, selectAccounts } from "claude-code-multi-account-core";

for (const { label, configDir } of await selectAccounts(fromProcess())) {
  console.log(label, configDir);   // e.g. "personal" "/home/me/.claude-personal"
}
```

Pass names, `selectAccounts(inputs, ["work"])`, to look only in the accounts a user chose.

**If your tool lets people choose**, show the `label` of each entry in `accounts` of `detect`, store its `configDir`, and launch with the
`launchEnv` that `accountAt` gives for that directory then. `overriddenBy` says when something else, such as an API key in the environment, would still replace that login.

## What it can help with

Use one of these or all of them. Each works without the others.

| You want to | Use |
|---|---|
| Know which account applies in a directory | `resolve` |
| List accounts, or launch as a given one | `list`, `env` |
| Tie a directory to an account | `claim`, or a `.claude-code-multi-account` file in it |
| Show who is logged in, and how much usage is left | `identity`, `usage` |
| Tell whether two accounts are the same login, or find the local name of one | `login`, `resolveReference` |
| Give an account another name, or rename it | `addAlias`, `renameAlias`, `homes` |
| Notice that somebody else is signed in than before | `confirmLogin` |
| Provide usage numbers, for your own program or for every tool on the machine | `usageSource`, `publishUsage` |
| Look in all accounts, or some | `selectAccounts` |
| Find a session, a project's sessions, or all sessions, in every account | `locateSession`, `sessionsForAll`, `allSessions` |
| Tell which account a transcript belongs to, for a tool with an index of its own | `accountOfFile`, `projectsDir` of an account |
| See which sessions are running | `liveSessions` |
| Remember that an account has run out, and until when | `markLimited`, `availableAt`, `limitFromUsage` |
| Choose the next account with usage left | `pick`, `next`, `pickFrom`, `nextFrom` |
| Continue a conversation on another account | `planMove`, `moveSession` |
| Switch which account plain `claude` uses (not on macOS) | `slot`, `adopt`, `activate` |

A few choices that matter when you build on it:

- **It does not guess.** A directory tied to an account that doesn't exist is an error, not a quiet
  run on the wrong login.
- **A cloned repository can't choose your account.** Account files inside git working trees are
  ignored unless you opt in.
- **Moving a conversation keeps the original**, and refuses to replace a copy that has gone its own
  way or is in use. `planMove` tells you when a move crosses organizations, so your tool can ask
  first.
- **Names say where, logins say who.** `work` is only your local name for a directory. To compare accounts,
  or to say which one something belongs to, use the login: Claude Code's own account and organization ids. Every
  operation takes a name, the id of a directory, or a login.
- **Usage limits are shared knowledge.** When one tool records a limit, the others can see it, and it
  applies to every directory with the same login.
  An account nobody has recorded a limit for counts as available.

## Without a library

The basics are small enough to follow by hand:

1. Accounts are the directories, or links to directories, `~/.claude-<name>`. `~/.claude` is the account `default`.
2. To run as `<name>`, set `CLAUDE_CONFIG_DIR` to its directory, or for a link to where it leads. For `default`, unset the variable;
   setting it to `~/.claude` makes Claude Code look for a different global config file.
3. Never copy credentials between accounts.

[SPEC.md](SPEC.md) has the exact rules that every tool follows. [docs/REFERENCE.md](docs/REFERENCE.md) has the exact behaviour of the
libraries.

## Just want to use several accounts?

[claude-code-multi-account](https://github.com/PeterSR/claude-code-multi-account) is a command line
switcher and launcher built on the Go library.

## Status

Version 0.4.0, a draft: names and behavior can still change between minor versions. The three
libraries are held to the same behavior by a shared suite of more than 1,700 cases. Their tests
also run on macOS and Windows machines, but nobody has signed in to Claude there with them yet. Some features read
Claude Code files that are not a documented interface; [docs/BACKGROUND.md](docs/BACKGROUND.md#claude-code-behaviour-the-spec-relies-on) lists what it relies on
and the versions it was checked against.

## Reference

- [SPEC.md](SPEC.md): the contract between tools. [spec/reserved.json](spec/reserved.json): reserved account names.
- [docs/REFERENCE.md](docs/REFERENCE.md): the behaviour of the libraries. [docs/BACKGROUND.md](docs/BACKGROUND.md): the reasons.
  [CHANGELOG.md](CHANGELOG.md): what changed.
- Libraries: [Go](go/README.md), [TypeScript](typescript/README.md), [Python](python/README.md).
- [PARITY.md](PARITY.md): every operation and its name in each language.
- [conformance/FORMAT.md](conformance/FORMAT.md): the case format, if you want to write another
  implementation. [SPEC-GAPS.md](conformance/SPEC-GAPS.md): open questions.

## Develop

You need Go 1.25 or newer, Node.js 22 or newer, Python 3.10 or newer, uv and Bash. Run `npm ci` in
`typescript` once. Then, from the repository root:

```sh
(cd typescript && npm run build && npm test)
(cd go && go vet ./... && go test ./...)
(cd python && uv run pytest -q)
python3 conformance/validate_cases.py
conformance/run.sh --require-all
```

The last command must report all three runners passing every case with no divergence.

MIT licensed, see [LICENSE](LICENSE). This is an independent project and is not affiliated with
Anthropic.
