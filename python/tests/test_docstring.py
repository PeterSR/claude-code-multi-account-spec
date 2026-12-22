"""The examples of the package docstring run, so that they cannot go stale."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

import claude_code_multi_account
from claude_code_multi_account import project_slug


def examples(doc: str) -> list[str]:
    """The indented blocks of the docstring."""
    blocks: list[str] = []
    lines: list[str] = []
    for line in [*doc.splitlines(), "end"]:
        if line.startswith("    "):
            lines.append(line)
        elif line.strip() or not lines:
            if lines:
                blocks.append(textwrap.dedent("\n".join(lines)).strip())
                lines = []
        else:
            lines.append(line)
    return blocks


def test_examples_of_the_package_docstring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    home = tmp_path.resolve() / "home"
    project = home / "p"
    work = home / ".claude-work"
    transcript = work / "projects" / project_slug(str(project)) / "s-1.jsonl"
    for path, content in ((transcript, "{}\n"), (work / ".claude.json", "{}"), (home / ".claude" / "settings.json", "{}")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    project.mkdir()
    for name in list(os.environ):
        if name.startswith(("CLAUDE", "ANTHROPIC", "XDG_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(project)
    monkeypatch.setattr(sys, "argv", ["example", str(transcript)])
    started: list[dict[str, str]] = []

    def run(argv: list[str], env: dict[str, str]) -> None:
        assert argv == ["claude"]
        started.append(env)

    monkeypatch.setattr(subprocess, "run", run)
    doc = claude_code_multi_account.__doc__
    assert doc is not None
    blocks = examples(doc)
    assert len(blocks) == 5
    names: dict[str, Any] = {"os": os, "subprocess": subprocess, "sys": sys}
    exec("from claude_code_multi_account import *", names)
    for block in blocks:
        exec(compile(block, "<docstring>", "exec"), names)
    assert len(started) == 2 and started[1]["CLAUDE_CONFIG_DIR"] == str(work)
    out = capsys.readouterr().out
    assert f"{work} s-1" in out and str(transcript) in out and f"work {transcript}" in out, out
