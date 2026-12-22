# Claude Code multi account spec

Does your tool do something with Claude Code? Then some of your users have two accounts, one from work and one of their own.
Claude Code keeps them in two directories, such as `~/.claude` and `~/.claude-work`. A tool that knows only `~/.claude` shows half
of their sessions, or starts Claude Code on the account that should not pay.

This project is a small spec and three libraries, for Go, TypeScript and Python. They find the accounts, start Claude Code as the
right one, and find the sessions of all of them. You write the same code for one account and for several.

## The three usual jobs

List the accounts, find the sessions of all of them, and start Claude Code as the account that applies in this directory.

**TypeScript**: `npm install claude-code-multi-account-core`

<!-- example: all -->
```ts
import { spawn } from "node:child_process";
import { allSessions, applyEnv, detect, fromProcess, launchEnv } from "claude-code-multi-account-core";

const inputs = fromProcess();

for (const account of (await detect(inputs)).accounts) console.log(account.label, account.configDir);

for (const session of (await allSessions(inputs)).sessions) console.log(session.transcriptPath);

spawn("claude", { env: applyEnv(process.env, await launchEnv(inputs)), stdio: "inherit" });
```

**Python**: `pip install claude-code-multi-account-core`

<!-- example: all -->
```python
import os, subprocess
import claude_code_multi_account as cc

inp = cc.from_process()

for account in cc.detect(inp).accounts:
    print(account.label, account.config_dir)

for session in cc.all_sessions(inp).sessions:
    print(session.transcript_path)

subprocess.run(["claude"], env=cc.apply_env(os.environ, cc.launch_env(inp)))
```

**Go**: `go get github.com/PeterSR/claude-code-multi-account-spec/go@latest`, imported as `multiaccount`, in a function that returns
an error

<!-- example: all -->
```go
in, err := multiaccount.FromProcess()
if err != nil {
	return err
}

claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{})
if err != nil {
	return err
}
for _, account := range claude.Accounts {
	fmt.Println(account.Label, account.ConfigDir)
}

found, err := multiaccount.AllSessions(in)
if err != nil {
	return err
}
for _, session := range found.Sessions {
	fmt.Println(session.TranscriptPath)
}

launch, err := multiaccount.LaunchEnv(in, multiaccount.ResolveOptions{})
if err != nil {
	return err
}
cmd := exec.Command("claude")
cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), launch.EnvDelta)
cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
return cmd.Run()
```

| The machine has | What this does |
|---|---|
| One account, the usual case | It lists `default`, with its sessions, and starts `claude` as always. Nothing has to be set up |
| Two accounts | It lists both, with the sessions of both. It starts the one that the user tied to this directory, else `default` |
| No Claude Code yet | `detect` gives the error `CLAUDE_NOT_FOUND`. The other two work: there are no sessions, and `claude` asks for a login |

Do not start Claude Code after an error. It would run on the wrong account without a word.

The README of each library has the rest: start an account that the user picked, show usage, write a status line, store something
per account, go on elsewhere after a limit.

## Where to read on

| | |
|---|---|
| [Go](go/README.md), [TypeScript](typescript/README.md), [Python](python/README.md) | How to use the libraries, with recipes |
| [SPEC.md](SPEC.md) | The rules that all tools share. Enough to write a tool without a library |
| [docs/REFERENCE.md](docs/REFERENCE.md) | What each function does, in every case |
| [docs/BACKGROUND.md](docs/BACKGROUND.md) | Why it is like this, and what it relies on in Claude Code |
| [PARITY.md](PARITY.md) | The name of each function in the three languages |
| [conformance/FORMAT.md](conformance/FORMAT.md) | The shared test cases, to check a library of your own |
| [CHANGELOG.md](CHANGELOG.md) | What changed, and what to do when you upgrade |

If you only want to use several accounts yourself, take
[claude-code-multi-account](https://github.com/PeterSR/claude-code-multi-account). It is a command line tool built on the Go library.

## What the libraries never do

- They do not copy or change a login, and they do not refresh a token.
- They do not use the network.
- They do not guess. A directory that is tied to an account that does not exist is an error.
- They do not let a cloned repository choose the account, unless you ask for that.

## Status

Version 0.5.0 is a draft. Names and behaviour can still change between minor versions. [SPEC.md, section
12](SPEC.md#12-versioning) says how.

It has been run for real only on Linux. macOS and Windows are simulated in the tests, and nobody has signed in to Claude Code
there with these libraries. The three libraries pass the same 2,985 test cases. Some functions read files of Claude Code
that are not documented, so a new version of it can break them.
[BACKGROUND.md](docs/BACKGROUND.md#claude-code-behaviour-the-spec-relies-on) lists which, and the versions that were checked.

## Work on it

You need Go 1.25, Node.js 22, Python 3.10, uv and Bash, or newer ones. Run `npm ci` in `typescript` once. Then:

```sh
(cd typescript && npm run build && npm test)
(cd go && go vet ./... && go test ./...)
(cd python && uv run pytest -q)
python3 conformance/validate_cases.py
conformance/run.sh --require-all
```

The last one has to say that all three libraries pass every case. The examples in the READMEs are run by the tests of each
language, on a machine with no account, one and two. What they have to print is in
[conformance/readme-examples.json](conformance/readme-examples.json).

[MIT](LICENSE). This project is independent and not affiliated with Anthropic.
