"""`find_session` and `organizations_of` where reading is difficult: pieces, long lines, what is closed or gone."""

from __future__ import annotations

import io
import json
import os
import random
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from claude_code_multi_account import (
    Inputs,
    MemoryFs,
    MultiAccountError,
    account_at,
    find_session,
    from_process,
    organizations_of,
    UnreadPath,
    project_slug,
)
from claude_code_multi_account.context import Context
from claude_code_multi_account.locate import MAX_LINE_BYTES, scan_transcript

SESSION = "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
ORG = "99999999-9999-4999-8999-999999999999"
OTHER = "88888888-8888-4888-8888-888888888888"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
TRANSCRIPT = f"/h/.claude/projects/-w/{SESSION}.jsonl"


class Pieces(MemoryFs):
    """Gives a transcript only in small pieces, and fails when somebody asks for all of it."""

    def __init__(self, data: bytes, seed: int) -> None:
        super().__init__({"/h/x": {"type": "file"}}, platform="linux", case_insensitive=False, now=NOW)
        self.data, self.random = data, random.Random(seed)

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        raise AssertionError(f"the whole of {path} was read")

    def open_read(self, path: str, *, nofollow: bool = False) -> io.BytesIO:
        pieces = self.random

        class Short(io.BytesIO):
            def read(self, size: int | None = -1) -> bytes:
                return super().read(pieces.choice([1, 2, 3, 7, 4096, 65535, 65536]))

        return Short(self.data)


def _line(size: int, **fields: Any) -> bytes:
    """A line of exactly `size` bytes without its newline."""
    empty = len(json.dumps({**fields, "pad": ""}, ensure_ascii=False).encode())
    return json.dumps({**fields, "pad": "x" * (size - empty)}, ensure_ascii=False).encode()


@pytest.mark.parametrize("seed", range(5))
def test_lines_split_over_pieces(seed: int) -> None:
    cwd = "/w/æ€😀"
    lines = [
        _line(MAX_LINE_BYTES + 1, type="credential_org", organizationUuid="too-long"),
        _line(3 * MAX_LINE_BYTES, type="credential_org", organizationUuid="far-too-long"),
        _line(MAX_LINE_BYTES, type="credential_org", organizationUuid="just-fits"),
        b"",
        b"\xff{",
        json.dumps({"cwd": cwd}, ensure_ascii=False).encode(),
        json.dumps({"type": "session-owner", "organizationUuid": ORG}).encode(),
    ]
    fs = Pieces(b"\n".join(lines) + b"\n" + json.dumps({"type": "session-owner", "organizationUuid": OTHER}).encode(), seed)
    ctx = Context(Inputs(env={}, cwd=None, home="/h", platform="linux", fs=fs, reserved=()))
    t = scan_transcript(ctx, "/h/x", project_slug(cwd))
    assert (t.cwd, t.orgs_seen, t.org_unknown) == (cwd, ["just-fits", ORG], True)
    assert t.owner is not None and t.owner.organization_uuid == ORG


def _machine(transcript: str) -> Inputs:
    fs = MemoryFs(
        {
            "/h/.claude.json": {"type": "file", "content": json.dumps({"oauthAccount": {"organizationUuid": ORG}})},
            TRANSCRIPT: {"type": "file", "content": transcript},
        },
        platform="linux",
        case_insensitive=False,
        now=NOW,
    )
    return Inputs(env={}, cwd=None, home="/h", platform="linux", fs=fs, reserved=())


def _crosses(*lines: str) -> object:
    inp = _machine("".join(lines))
    found = find_session(inp, SESSION)
    assert found is not None
    return organizations_of(inp, found.session, found.account).crosses


def test_an_organization_that_cannot_be_read_is_never_false(monkeypatch: pytest.MonkeyPatch) -> None:
    same = json.dumps({"type": "session-owner", "organizationUuid": ORG}) + "\n"
    assert _crosses(same) is False
    deep = "[" * 30000 + "]" * 30000
    about, other = '{"type":"credential_org","x":%s,"organizationUuid":"%s"}\n' % (deep, OTHER), '{"type":"user","x":%s}\n' % deep
    # how deep Python follows differs with its version and the size of the stack
    assert _crosses(same, about) in ("unknown", True)
    assert _crosses(same, other) is False
    loads = json.loads

    def shallow(text: str, **options: Any) -> Any:
        if "[" * 1000 in text:
            raise RecursionError
        return loads(text, **options)

    with monkeypatch.context() as m:
        m.setattr(json, "loads", shallow)
        assert _crosses(same, about) == "unknown"
        assert _crosses(same, other) is False
    digits = "1" * 5000
    assert _crosses(same, '{"type":"credential_org","n":%s,"organizationUuid":"%s"}\n' % (digits, OTHER)) is True
    assert _crosses(same, '{"type":"credential_org","organizationUuid":"\\ud800"}\n') == "unknown"


@pytest.mark.parametrize(
    "target, state",
    [
        ("/data/old", "gone"),
        ("../../data/old", "gone"),
        # `link` leads to a drive that is away: the system would look for `/mnt/usb/old`, not `/data/old`
        ("/data/link/../old", "unreadable"),
        ("../../data/link/../old", "unreadable"),
        ("/data/through", "unreadable"),
    ],
)
def test_two_dots_after_a_link_say_nothing_about_gone(target: str, state: str) -> None:
    fs = MemoryFs(
        {
            "/h/.claude": {"type": "dir"},
            "/data/link": {"type": "symlink", "target": "/mnt/usb/x"},
            "/data/through": {"type": "symlink", "target": "link/../old"},
            "/h/.claude-work": {"type": "symlink", "target": target},
        },
        platform="linux",
        case_insensitive=False,
        now=NOW,
    )
    inp = Inputs(env={}, cwd=None, home="/h", platform="linux", fs=fs, reserved=())
    assert account_at(inp, "/h/.claude-work", logins=False).state == state


def test_the_transcript_is_read_again(tmp_path: Path) -> None:
    inp = _machine(json.dumps({"type": "session-owner", "organizationUuid": ORG}) + "\n")
    found = find_session(inp, SESSION)
    assert found is not None and found.session.cwd is None and found.session.orgs_seen is None
    gone = replace(found.session, transcript_path="/h/.claude/projects/-w/nothing.jsonl")
    with pytest.raises(MultiAccountError) as error:
        organizations_of(inp, gone, "default")
    assert (error.value.code, error.value.path) == ("IO_ERROR", gone.transcript_path)
    with pytest.raises(MultiAccountError) as error:
        organizations_of(inp, replace(found.session, transcript_path="a.jsonl"), "default")
    assert error.value.code == "INVALID_ENTRY"


@pytest.mark.skipif(sys.platform == "win32" or os.getuid() == 0, reason="needs modes that close")
def test_closed_gone_and_looping_on_disk(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    default, work = home / ".claude", home / ".claude-work"
    folder = default / "projects" / "-w"
    folder.mkdir(parents=True)
    (folder / f"{SESSION}.jsonl").write_text(json.dumps({"cwd": "/w"}) + "\n")
    (home / ".claude.json").write_text("{}")
    inp = from_process({"HOME": str(home)})

    def outcome(last_on: Path | None = None) -> object:
        try:
            found = find_session(inp, SESSION, last_on=last_on)
        except MultiAccountError as error:
            return error.code
        return None if found is None else (found.account.label, found.session.cwd, found.unread)

    plain: tuple[str, str, list[UnreadPath]] = ("default", "/w", [])
    assert outcome() == plain
    # a link that is left of a deleted account does no harm
    work.symlink_to(home / "deleted")
    assert outcome() == plain and outcome(work) == plain
    # one into what is not there may be a drive
    work.unlink()
    work.symlink_to(home / "drive" / "work")
    assert outcome() == ("default", "/w", [UnreadPath(str(work), "ACCOUNT_UNAVAILABLE")]) and outcome(work) == "ACCOUNT_UNAVAILABLE"
    work.unlink()
    work.symlink_to(work)
    assert outcome(work) == "ACCOUNT_UNAVAILABLE"
    work.unlink()
    other = work / "projects" / "-w"
    other.mkdir(parents=True)
    (work / ".claude.json").write_text("{}")
    other.chmod(0)
    try:
        assert outcome() == ("default", "/w", [UnreadPath(str(other), "IO_ERROR")])
        assert outcome(work) == "ACCOUNT_UNAVAILABLE"
        assert outcome(default) == ("default", "/w", [UnreadPath(str(other), "IO_ERROR")])
        with pytest.raises(MultiAccountError) as error:
            find_session(inp, f"work:{SESSION}")
        assert (error.value.code, error.value.path) == ("IO_ERROR", str(other))
        (folder / f"{SESSION}.jsonl").unlink()
        assert outcome() == "IO_ERROR"
    finally:
        other.chmod(0o755)


def _two_homes(**settings: Any) -> Inputs:
    """`default` and `work` with one login and a copy each."""
    login = json.dumps({"oauthAccount": {"accountUuid": OTHER, "organizationUuid": ORG}})
    fs = MemoryFs(
        {
            "/h/.claude.json": {"type": "file", "content": login},
            TRANSCRIPT: {"type": "file", "content": '{"cwd":"/w"}\n'},
            "/h/.claude-work/.claude.json": {"type": "file", "content": login},
            f"/h/.claude-work/projects/-w/{SESSION}.jsonl": {"type": "file", "content": '{"cwd":"/w"}\n'},
            **settings,
        },
        platform="linux",
        case_insensitive=False,
        now=NOW,
    )
    return Inputs(env={}, cwd=None, home="/h", platform="linux", fs=fs, reserved=())


@pytest.mark.parametrize(
    "extra, status",
    [
        ({}, "none"),
        ({"/h/.claude-work/sessions": {"type": "dir", "unlistable": True}}, "unknown"),
        ({"/h/.claude-work/sessions/7.json": {"type": "file", "unreadable": True}}, "unknown"),
        ({"/h/.claude-work/sessions": {"type": "file"}}, "none"),
    ],
)
def test_status_is_over_every_copy(extra: dict[str, Any], status: str) -> None:
    found = find_session(_two_homes(**extra), SESSION)
    assert found is not None and found.account.name == "default"
    assert (found.status, found.session.status, found.others[0].session.status) == (status, "none", "none")


def test_the_first_home_in_the_order_of_detect_says_why() -> None:
    """A login means both homes, and neither has the session: the path is that of `default`, whatever its name."""
    login = f"{OTHER}.{ORG}"
    closed = {"type": "dir", "unsearchable": True}
    inp = _two_homes(**{"/h/.claude/projects/-x": closed, "/h/.claude-work/projects/-a": closed})
    other = SESSION.replace("4", "5")
    with pytest.raises(MultiAccountError) as error:
        find_session(inp, f"{login}:{other}")
    assert (error.value.code, error.value.path) == ("IO_ERROR", "/h/.claude/projects/-x")


def test_sessions_sent_to_what_is_not_looked_in() -> None:
    away = {"type": "file", "content": json.dumps({"env": {"CLAUDE_CONFIG_DIR": "/elsewhere"}})}
    for logins in (True, False):
        inp = _two_homes(**{"/h/.claude/settings.json": away})
        found = find_session(inp, SESSION, logins=logins)
        assert found is not None and found.account.name == "work"
        assert (found.others, found.unread) == ([], [UnreadPath("/h/.claude/settings.json", "CONFIG_DIR_REDIRECTED")])
        with pytest.raises(MultiAccountError) as error:
            find_session(inp, SESSION, last_on="/h/.claude", logins=logins)
        assert (error.value.code, error.value.path) == ("CONFIG_DIR_REDIRECTED", "/h/.claude/settings.json")
