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

Every operation takes an `Inputs` value (environment, working directory, home, platform,
filesystem, clock, process table), so it can run against `MemoryFs` in tests. `from_process()`
fills it from the running process. The full list of operations is in the spec and in
[PARITY.md](../PARITY.md).

For a ready-made switcher and launcher, see
[claude-code-multi-account](https://github.com/PeterSR/claude-code-multi-account).

From this directory, run `uv run pytest -q`. MIT licensed, see [LICENSE](LICENSE).
