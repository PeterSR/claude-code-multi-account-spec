"""Start Claude Code the way it has to be started here, on one account or several.

A program that supports the usual single account needs nothing more than this to support the others: run it with the
arguments you would give `claude`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from claude_code_multi_account import MultiAccountError, apply_env, detect, from_process, launch_env


def main(argv: list[str]) -> int:
    inp = from_process()
    try:
        claude = detect(inp)
        change = launch_env(inp)  # never start Claude Code when this fails: it would run on the wrong account
    except MultiAccountError as e:
        print(f"{e.code}: {e}" + (f" ({e.path})" if e.path else ""), file=sys.stderr)
        return 1
    for account in claude.accounts:
        print(f"account {account.name or account.config_dir}: {account.config_dir}", file=sys.stderr)
    for entry in claude.unavailable:
        print(f"cannot read {entry.name or entry.config_dir}: {entry.state}", file=sys.stderr)
    for warning in change.warnings:
        print(f"warning: {warning.code} {warning.path or ''}".rstrip(), file=sys.stderr)
    env = apply_env(os.environ, change)
    program = shutil.which("claude", path=env.get("PATH"))
    if program is None:
        print("claude is not on PATH", file=sys.stderr)
        return 127
    return subprocess.run([program, *argv], env=env).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
