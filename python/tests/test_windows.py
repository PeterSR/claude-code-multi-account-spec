"""The active slot (B7) on a real Windows, with its junctions and file links."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from claude_code_multi_account import FixedClock, Inputs, OsFs, activate, adopt, create, slot


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_the_slot(tmp_path: Path) -> None:
    home = Path(os.path.realpath(tmp_path))
    (home / ".claude").mkdir()
    (home / ".claude" / "settings.json").write_text("{}")
    (home / ".claude.json").write_text('{"first":1}')
    clock = FixedClock(datetime(2026, 12, 1, tzinfo=timezone.utc))
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="win32", fs=OsFs(), clock=clock, case_insensitive=True)
    other = create(inp, "other")
    Path(other.config_dir, ".claude.json").write_text('{"second":2}')

    adopted = adopt(inp, "work")
    assert (adopted.state, adopted.name) == ("managed", "work")
    assert (home / ".claude" / "settings.json").read_text() == "{}"
    for name, content in [("other", '{"second":2}'), ("work", '{"first":1}')] * 3:
        assert activate(inp, name).name == name
        now = slot(inp)
        assert (now.state, now.name) == ("managed", name)
        assert (home / ".claude.json").read_text() == content
        assert (home / ".claude" / ".claude.json").read_text() == content
    assert (home / ".claude" / "settings.json").read_text() == "{}"
    assert [p for p in os.listdir(home) if ".tmp." in p or p.endswith(".lock")] == []
