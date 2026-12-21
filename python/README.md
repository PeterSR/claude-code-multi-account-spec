# claude-code-multi-account-core

Python library for version 0.4.0 of the
[Claude Code multi account spec](https://github.com/PeterSR/claude-code-multi-account-spec): where
several Claude Code accounts live on one machine (`~/.claude-<name>`), which one applies in a
directory, and building blocks such as session lookup, handover between accounts and limit
records. Import it as `claude_code_multi_account`. Requires Python 3.10 or newer.

```sh
pip install claude-code-multi-account-core
```

```python
import claude_code_multi_account as multi_account

inp = multi_account.from_process()
res = multi_account.resolve(inp)
print(res.account, res.config_dir)

for hit in multi_account.locate_session(inp, "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"):
    print(hit.account, hit.cwd, hit.status)
```

Plan and perform a hop of a session to another account (B8), then read where it came from:

```python
ref = "work:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
plan = multi_account.plan_move(inp, ref, "personal")  # changes nothing
if plan.crosses_org is False:
    multi_account.move_session(inp, ref, "personal")
print(multi_account.ancestors(inp, "personal:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"))
```

Accounts are homes with names. `create` makes a managed home under the OS data directory and gives it a first
alias (a link, a junction on Windows, a small file on macOS); `add_alias`, `rename_alias` and `remove_alias` change
its names without moving anything, and `homes` lists every home once with all of them. Wherever an account is
taken, any reference works: a name, a home id (`h.7f3a9c2e41b0`), or the ids of a login, which
`resolve_reference` turns into the homes signed in to it. `confirm_login` records which login a home is meant for.

```python
made = multi_account.create(inp, "work")  # made.home is the id, made.config_dir the path to launch with
multi_account.add_alias(inp, "work", "caterflow")
multi_account.rename_alias(inp, "work", "bigco")
print(multi_account.resolve_reference(inp, made.home).homes)  # ["bigco"]
```

Every operation takes an `Inputs` value (environment, working directory, home, platform,
filesystem, clock, process table), so it can run against `MemoryFs` in tests. `from_process()`
fills it from the running process. The full list of operations is in the spec and in
[PARITY.md](../PARITY.md).

For a ready-made switcher and launcher, see
[claude-code-multi-account](https://github.com/PeterSR/claude-code-multi-account).

From this directory, run `uv run pytest -q`. MIT licensed, see [LICENSE](LICENSE).
