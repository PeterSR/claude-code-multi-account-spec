"""Every Python example of the READMEs is run on a machine with no account, with one and with two.

What each has to do is in conformance/readme-examples.json, for all languages.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from claude_code_multi_account import project_slug

PYTHON = Path(__file__).resolve().parents[1]
WANT: dict[str, Any] = json.loads((PYTHON.parent / "conformance" / "readme-examples.json").read_text("utf-8"))

# The recipes leave out their imports and `inp`. An error of the library ends an example with its code.
RUNNER = """
import json, os, subprocess, sys
from dataclasses import replace
from datetime import datetime, timezone
import claude_code_multi_account as cc

code = open(sys.argv[1], encoding="utf-8").read()
names = {"__name__": "__main__"}
if "import claude_code_multi_account" not in code:
    names.update(json=json, os=os, subprocess=subprocess, sys=sys, replace=replace, datetime=datetime, timezone=timezone, cc=cc, inp=cc.from_process())
try:
    exec(compile(code, "<README.md>", "exec"), names)
except cc.MultiAccountError as error:
    sys.exit(error.code)
"""


def examples() -> dict[str, str]:
    """The examples by name. One without a name is a failure, since nothing would run it."""
    out: dict[str, str] = {}
    for file in (PYTHON.parent / "README.md", PYTHON / "README.md"):
        for name, code in re.findall(r"(?:<!-- example: ([a-z-]+) -->\n)?```python\n(.*?)```\n", file.read_text("utf-8"), re.S):
            assert name, f"{file}: an example without a name:\n{code}"
            out[name] = code
    return out


def test_every_example_is_checked() -> None:
    assert sorted(examples()) == sorted(WANT["examples"])


@pytest.mark.skipif(sys.platform == "win32", reason="needs a shell script as claude")
@pytest.mark.parametrize("name, machine", [(n, m) for n, machines in WANT["examples"].items() for m in machines])
def test_example(name: str, machine: str, tmp_path: Path) -> None:
    home = tmp_path.resolve() / "home"
    project = home / "client"
    project.mkdir(parents=True)

    def fill(text: str) -> str:
        return text.replace("{home}", str(home)).replace("{slug}", project_slug(str(project))).replace("{true}", "True")

    files = {**({} if machine == "none" else WANT["machines"]["one"]), **WANT["machines"][machine]}
    for i, (file, content) in enumerate(files.items()):
        path = home / fill(file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fill(json.dumps(content)) + "\n", "utf-8")
        os.utime(path, (1_700_000_000 + 60 * i,) * 2)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    claude = binaries / "claude"
    claude.write_text('#!/bin/sh\necho "claude${1:+ $*} on ${CLAUDE_CONFIG_DIR:-default}"\n')
    claude.chmod(0o755)
    code = tmp_path / "example.py"
    code.write_text(examples()[name], "utf-8")

    env = {"HOME": str(home), "PATH": str(binaries), "PYTHONPATH": str(PYTHON / "src"), "PYTHONUNBUFFERED": "1"}
    env |= {key: fill(value) for key, value in WANT["env"].get(machine, {}).items()}
    run = subprocess.run([sys.executable, "-c", RUNNER, str(code)], cwd=project, env=env, input=fill(json.dumps(WANT["stdin"])), capture_output=True, text=True)
    expected = WANT["examples"][name][machine]
    if isinstance(expected, str):
        assert (run.returncode, run.stderr) == (1, expected + "\n")
    else:
        assert (run.stderr, run.stdout) == ("", "".join(fill(line) + "\n" for line in expected))
