# Python library for several Claude Code accounts

Some people have two Claude Code accounts on one machine, `~/.claude` and `~/.claude-work`. This package finds them, starts
Claude Code as the right one, and finds the sessions of all of them. With one account the same code works, and nothing has to be
set up.

```sh
pip install claude-code-multi-account-core
```

Python 3.10 or newer, no dependencies. The name to import is another one, `claude_code_multi_account`.

## The three usual jobs

### List the accounts

<!-- example: list -->
```python
import claude_code_multi_account as cc

claude = cc.detect(cc.from_process())  # CLAUDE_NOT_FOUND: Claude Code has not been used here
for account in claude.accounts:
    print(account.label, account.config_dir)
for other in claude.unavailable:
    print(other.label, "is", other.state)
```

Show `label` to people. `unavailable` has the others: `unreadable`, such as one on a drive that is not mounted, `gone`, mostly a
link that is left of a deleted account, or `conflict`. Pass over one that is `gone`.
`complete` is false when something may be missing. Show both, or the user looks for sessions that you left out.

### Start Claude Code

As the account that applies in this directory:

<!-- example: start-here -->
```python
import os, subprocess
import claude_code_multi_account as cc

launch = cc.launch_env(cc.from_process())  # after an error do not start it: it would run on the wrong account
subprocess.run(["claude"], env=cc.apply_env(os.environ, launch))
```

Show `launch.warnings` to the user. One can say, for example, that an account could not be read and may
have claimed this directory. Leave out those whose `state` is `gone`.

As the account that the user chose:

<!-- example: start-chosen -->
```python
import os, subprocess
import claude_code_multi_account as cc

account = cc.select_accounts(cc.from_process(), ["work"])[0]  # ACCOUNT_NOT_FOUND: there is no such account
if account.overridden_by:
    print("another login is used, because of", account.overridden_by)  # such as ANTHROPIC_API_KEY
subprocess.run(["claude"], env=cc.apply_env(os.environ, account.launch_env))
```

Always apply the whole change with `apply_env`. Do not set `CLAUDE_CONFIG_DIR` yourself: for `~/.claude` it has to be unset, or
Claude Code looks signed out.

### Find the sessions of all accounts

<!-- example: sessions -->
```python
from pathlib import Path
import claude_code_multi_account as cc

found = cc.all_sessions(cc.from_process())
for session in found.sessions:  # newest first
    lines = Path(session.transcript_path).read_bytes().splitlines()
    print(session.account or session.config_dir, session.id, len(lines))
for path in found.unread:
    print("there may be more sessions in", path)
```

`sessions_for_all(inp, os.getcwd())` gives those of one project, and `locate_session(inp, id)` finds one by its id. `account` is None
for a directory without a name.

## Which function do I want?

| You want to | Use |
|---|---|
| Know every account on this machine | `detect` |
| Know which account this program runs on | `detect`, field `current` |
| Get the accounts that have a name, or those that the user named | `select_accounts` |
| Start Claude Code in this directory | `launch_env`, `apply_env` |
| Get an account back from a path that you stored | `account_at` |
| Know which account a transcript belongs to | `account_of_file` |
| List sessions | `all_sessions`, `sessions_for_all` |
| Find a session by its id, and go on with it | `find_session` |
| See every copy of a session, with who had it | `locate_session` |
| Know whether to ask before an account goes on with it, and how to resume it | `organizations_of` |
| Show the sessions that run, and what they are doing | `live_sessions`, with `records` |
| Know which account one running Claude Code works on | `account_of_process` |
| Know which account called your hook or status line | `account_of_hook` |
| See how much is used | `usage` |
| Remember a limit, and pick another account | `mark_limited`, `next_from` |
| Go on with a session on another account | `plan_move`, `move_session` |
| Make an account, or tie a directory to one | `create`, `claim` |

`detect` is for everything on the machine. `select_accounts` is for accounts with a name.
[PARITY.md](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/PARITY.md) lists every function, and the
[reference](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/docs/REFERENCE.md#find-an-operation) says exactly
what each one does.

## Recipes

These leave out the imports. `cc` is the package, and `inp` is `cc.from_process()`. Look once, then decide. Do not keep a result
while you wait for something: the user can switch accounts meanwhile.

### Show the usage of all accounts

<!-- example: usage -->
```python
for account in cc.detect(inp).accounts:
    used = cc.usage(inp, account)  # None when nobody knows
    percent = used.windows.get("five_hour", {}).get("utilization") if used else None
    if percent is None:
        print(account.label, "unknown")
    else:
        print(account.label, percent, "percent, old:", used.stale)
```

Run all of it again for each poll, so that new accounts show up. The library asks no server. It gives what Claude Code or another
tool wrote down last. A tool that has newer numbers shares them with `publish_usage`. Two accounts with the same `login` share one
limit, so do not add them up.

### A status line or a hook

<!-- example: status-line -->
```python
hook = cc.account_of_hook(inp, json.load(sys.stdin), logins=False)
if hook.account:
    print(hook.account.label)
```

`account` is None when it cannot be told, and `reason` says why. Do not use `current` of `detect` there: Claude Code can take the
variable for the account out of the environment of a hook.

`logins=False` skips the files that say who is signed in. Use it for whatever runs often. `login` and `overridden_by` are None then.

### Store something about an account

To remember which account the user chose, store its `config_dir`, and get the account back with `account_at`. Never store `launch_env`: the right
one can change. To group data that belongs to the directory, such as sessions or a cache, use the `key`. Do not start an account by
its `key`: that is the real path, and on macOS the login belongs to the path as it is written. Use the `login` for what belongs to
the person, such as limits.

<!-- example: store -->
```python
stored = [account.config_dir for account in cc.select_accounts(inp)]  # write one of these to your settings

# later, in another run
if stored:
    account = cc.account_at(inp, stored[-1])
    print(account.label, account.state, account.config_dir)  # start it with account.launch_env
```

`state` is `ok`, `gone` or `unreadable`. `gone` means that nothing is there now, which is normal for `default` and for an account
that has not been used yet. Pass over it, and keep what you stored. `unreadable` means that nobody can tell now, for example
because a drive is not mounted: stop, and keep what you stored.

### Go on with a session

`find_session` looks in every account. Give it the `config_dir` that the session last ran on as `last_on` when you stored it.

<!-- example: resume -->
```python
session_id = "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
found = cc.find_session(inp, session_id)  # ACCOUNT_UNAVAILABLE: what it last ran on cannot be read now, take no other
if found is None:
    print("no account has it")
else:
    print(found.account.label, len(found.others))
    if found.status in ("live", "unknown"):
        print("it is running already, or may be: ask the user first")
    else:
        orgs = cc.organizations_of(inp, found.session, found.account)
        if orgs.ask:
            print("another organization is signed in there now: ask the user first", orgs.from_, orgs.to)
        elif orgs.resume is None or orgs.resume.cwd is None:
            print("Claude Code would not find it from here, or nobody knows in which directory it ran")
        else:
            env = cc.apply_env(os.environ, found.account.launch_env)
            # Claude Code finds the session only from there
            subprocess.run(["claude", *orgs.resume.args], cwd=orgs.resume.cwd, env=env)
```

- When the user has agreed, go on with the same `orgs.resume`.
- `found.status` is about every account that has the session. That of `found.session` is about this one only, and a session that
  was started before `~/.claude` was switched can run in another one.
- When the user chose the account, give it as `on`: a reference or an account object. Then no other one is taken. Leave `on` out
  when the user chose none: `on=None` is no account, and is `ACCOUNT_NOT_FOUND`.
- The error `CONFIG_DIR_REDIRECTED` means that the settings of an account keep its sessions in another directory. `target` of the
  error says where, and the reference has
  [the way on](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/docs/REFERENCE.md#accounts-that-send-their-sessions-elsewhere).
- To go on with it on another account, [move it there](#go-on-with-a-session-on-another-account).

`cc.account_of_process(inp, pid)` says on which account a running Claude Code works. It looks at every account, which takes a
few milliseconds, so do not call it for each process in a loop: `cc.live_sessions(inp, account, records=True)` gives all of one
account at once. When `account` is None, `reason` says why.
For `"switched"`, `recorded_in` is the account that it began on. On macOS and Windows it can be wrong after a link was changed,
and while `~/.claude` is a link it answers only for sessions on the account that the link leads to now
([What is not seen](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/docs/REFERENCE.md#what-is-not-seen)).

### Put files of your own in every account

For a tool that installs a skill or a command. It leaves out `custom` accounts, which are directories that the user keeps somewhere
else. On a new machine it takes the place where Claude Code will look.

<!-- example: own-files -->
```python
try:
    accounts = cc.detect(inp, logins=False).accounts
    dirs = [account.config_dir for account in accounts if account.kind != "custom"]
except cc.MultiAccountError as error:
    if error.code != "CLAUDE_NOT_FOUND":
        raise
    dirs = [cc.canonical_path(inp.home, "default", inp.platform)]
print(*dirs)
```

[SPEC.md, section 10](https://github.com/PeterSR/claude-code-multi-account-spec/blob/main/SPEC.md#10-what-a-tool-must-never-do) lists
the files that a tool must not copy between accounts.

### React to a limit

A status line gets the limits from Claude Code. Write them down, and every tool on the machine knows:

<!-- example: limit-record -->
```python
payload = json.load(sys.stdin)
limits = cc.limit_from_status_line(payload, datetime.now(timezone.utc))
if limits:  # most of the time there is none, and nothing is read
    account = cc.account_of_hook(inp, payload).account
    # None when nobody knows, and a list with a key or another login in it: then it is not the limit of this login
    if account and account.overridden_by == []:
        for limit in limits:
            cc.mark_limited(inp, account, replace(limit, updated_by="my-tool"))  # replace is from dataclasses
            print(account.label, "is limited until", limit.until[:4])
```

Then find another account that has no limit now:

<!-- example: limit-next -->
```python
names = [account.name for account in cc.select_accounts(inp, logins=False)]
following = cc.next_from(inp, names, "default")
print(f"go on with {following}" if following else "every account has a limit")
```

With one account that is not limited, the answer is that account.

### Go on with a session on another account

<!-- example: move -->
```python
session = "default:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
plan = cc.plan_move(inp, session, "work")  # changes nothing
if plan.crosses_org is not False:  # "unknown" is true in an `if`
    raise SystemExit(f"ask the user: the admins of {plan.to} can read it then ({plan.reason})")
resume = cc.move_session(inp, session, "work").resume  # SESSION_LIVE: it still runs in one of the two
account = cc.select_accounts(inp, ["work"])[0]
subprocess.run(["claude", *resume.args], cwd=resume.cwd, env=cc.apply_env(os.environ, account.launch_env))
```

`resume` has `--allow-account-switch` when Claude Code would refuse without it. That works with `--print`; without it, Claude Code asks the user itself. The original stays where it was. A move needs
accounts with a `name`. `find_session` gives the account and the id for `session`:
`cc.format_session_ref(found.account.name, found.id)`. Look at `found.status` first: a move refuses a session that runs in one of
the two accounts, and does not see one that runs in a third.

## Only in Python

- **Errors** are `MultiAccountError`. `str(error)` is only the message. The `code`, such as `ACCOUNT_NOT_FOUND`, and the `path` are
  fields.
- **The time** comes from `inp.clock`, so `available`, `pick` and `next_from` take no `now`, unlike in Go and TypeScript.
- **Tests.** `from_process(env)` takes an environment. Set `HOME` in it, and `USERPROFILE` on Windows, and your test does not see the
  accounts of the person who runs it. `MemoryFs` is a file system in memory. For `account_of_process`, start a child process such
  as `sleep 60` with a `HOME` and a `CLAUDE_CONFIG_DIR` of its own. On Linux that is enough.
- **`from`** is a keyword, so the field of `organizations_of` and `plan_move` is `from_`.

[MIT](LICENSE)
