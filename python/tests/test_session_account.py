"""What no shared case can show: a file that vanishes between two looks, a line that the JSON parser gives up on, the
paths in messages, and a hook of a process that runs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import EllipsisType

import pytest

from claude_code_multi_account import (
    DetectedAccount,
    EmptyProcessTable,
    Inputs,
    MultiAccountError,
    OsFs,
    UnreadPath,
    account_of_hook,
    detect,
    find_session,
    from_process,
    launch_env,
    organizations_of,
    parse_session_ref,
    select_accounts,
)

A = "11111111-1111-4111-8111-111111111111"
ORG = "99999999-9999-4999-8999-999999999999"
LOGIN = {"oauthAccount": {"accountUuid": A, "organizationUuid": ORG}}


def _machine(home: Path, files: dict[str, object]) -> Inputs:
    """A home with these files. A value that begins with "->" makes a link, and `None` a directory."""
    home = home.resolve()
    for name, content in files.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            path.mkdir(exist_ok=True)
        elif isinstance(content, str) and content.startswith("->"):
            path.symlink_to(content[2:])
        else:
            path.write_text(content if isinstance(content, str) else json.dumps(content), "utf-8")
    return from_process({"HOME": str(home), "USERPROFILE": str(home)})


class _Vanishing(OsFs):
    """Removes a file before the second look at it."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self.path, self.looks = path, 0

    def lstat(self, path: str):  # type: ignore[no-untyped-def]
        if path == self.path:
            self.looks += 1
            if self.looks == 2:
                os.remove(path)
        return super().lstat(path)


def test_a_transcript_that_vanishes(tmp_path: Path) -> None:
    """It was in its folder a moment ago and may still be somewhere, so nobody says that there is no such session."""
    inp = _machine(tmp_path, {
        ".claude.json": "{}", ".claude/projects/-p/s-1.jsonl": "{}\n",
        ".claude-b/.claude.json": "{}", ".claude-b/projects/-p/s-1.jsonl": "{}\n",
    })
    folder = os.path.join(inp.home, ".claude", "projects", "-p")
    found = find_session(replace(inp, fs=_Vanishing(os.path.join(folder, "s-1.jsonl"))), "s-1")
    assert found is not None and found.account.name == "b"
    assert found.unread == [UnreadPath(folder, "IO_ERROR")]


@pytest.mark.parametrize("depth", [100, 30000])
def test_an_owner_line_that_is_too_deep(depth: int, tmp_path: Path) -> None:
    """Claude Code reads a line that is nested deeper than the parser here goes, so its organization is not known."""
    owner = json.dumps({"type": "session-owner", "accountUuid": A, "organizationUuid": ORG}) + "\n"
    deep = f'{{"type":"session-owner","organizationUuid":"{ORG}","x":{"[" * depth}{"]" * depth}}}\n'
    try:
        json.loads(deep)
        unknown = False  # this parser follows it, so the line is just read
    except RecursionError:
        unknown = True
    inp = _machine(tmp_path, {".claude.json": "{}", ".claude-b/.claude.json": LOGIN, ".claude/projects/-p/s-1.jsonl": owner + deep})
    found = find_session(inp, "s-1")
    assert found is not None
    asked = organizations_of(inp, found.session, "b")
    assert (asked.crosses, asked.ask) == (("unknown", True) if unknown else (False, False))


@pytest.mark.skipif(sys.platform == "win32", reason="links")
def test_messages_name_the_path(tmp_path: Path) -> None:
    """What a program prints is only the message."""
    inp = _machine(tmp_path, {
        ".claude.json": "{}", ".claude-old": "->nowhere/old",
        ".claude-work/settings.json": {"env": {"CLAUDE_CONFIG_DIR": "/elsewhere"}}, ".claude-work/.claude.json": "{}",
    })
    old, work = os.path.join(inp.home, ".claude-old"), os.path.join(inp.home, ".claude-work")
    with pytest.raises(MultiAccountError) as raised:
        select_accounts(inp, ["old"])
    assert (raised.value.code, raised.value.path) == ("ACCOUNT_UNAVAILABLE", old) and str(raised.value).count(old) == 1
    with pytest.raises(MultiAccountError) as raised:
        find_session(inp, "work:s-1")
    error = raised.value
    assert (error.code, error.path, error.target) == ("CONFIG_DIR_REDIRECTED", os.path.join(work, "settings.json"), "/elsewhere")
    assert "/elsewhere" in str(error) and os.path.join(work, "settings.json") in str(error)
    warned = [w for w in launch_env(inp).warnings if w.code == "ACCOUNT_UNAVAILABLE"]
    assert [(w.path, w.state) for w in warned] == [(old, "unreadable")]  # the directory that held it is missing too


def test_no_account_is_not_the_same_as_none_given(tmp_path: Path) -> None:
    inp = _machine(tmp_path, {".claude.json": "{}", ".claude/projects/-p/s-1.jsonl": "{}\n"})
    current = detect(inp).current
    assert isinstance(current, DetectedAccount)
    accepted: list[DetectedAccount | str | EllipsisType] = [..., "", current, "default"]
    for on in accepted:
        found = find_session(inp, "s-1", on=on)
        assert found is not None and (found.id, found.account.name) == ("s-1", "default")
    refused: list[tuple[DetectedAccount | str | None, str, str]] = [
        (None, "s-1", "ACCOUNT_NOT_FOUND"), (current, "default:s-1", "INVALID_ENTRY"), ("default", "default:s-1", "INVALID_ENTRY")]
    for other, id, code in refused:
        with pytest.raises(MultiAccountError) as raised:
            find_session(inp, id, on=other)
        assert raised.value.code == code
    with pytest.raises(TypeError):
        find_session(inp, "s-1", on=1)  # type: ignore[arg-type]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs /proc")
def test_a_hook_after_a_switch(tmp_path: Path) -> None:
    """A child stands for Claude Code, and its record says where it was started."""
    inp = _machine(tmp_path, {
        "a/.claude.json": "{}", "b/.claude.json": "{}", ".claude-a": "->a", ".claude-b": "->b", ".claude": "->b",
        "a/sessions": None, "b/sessions": None,
    })
    payload = {"transcript_path": os.path.join(inp.home, ".claude", "projects", "-p", "s-1.jsonl"), "session_id": "s-1"}
    # without a process table nothing is known of a switch
    hook = account_of_hook(replace(inp, processes=EmptyProcessTable()), payload)
    assert hook.account is not None and (hook.account.name, hook.reason) == ("b", None)
    sleep = shutil.which("sleep")
    assert sleep is not None
    child = subprocess.Popen([sleep, "60"])
    try:
        info = inp.processes.lookup(child.pid)
        assert info is not None and info.proc_start
        record = {"pid": child.pid, "sessionId": "s-1", "procStart": info.proc_start, "pidDomain": inp.caller_pid_domain}
        for pid_variable in ({"CLAUDE_PID": str(child.pid)}, {}):  # else the session id decides
            asking = replace(inp, env={**inp.env, **pid_variable})
            for directory, want in (("a", (None, "switched")), ("b", ("b", None))):
                path = Path(inp.home, directory, "sessions", f"{child.pid}.json")
                path.write_text(json.dumps(record))
                hook = account_of_hook(asking, payload)
                path.unlink()
                assert (None if hook.account is None else hook.account.name, hook.reason) == want
    finally:
        child.kill()
        child.wait()


@pytest.mark.parametrize("payload", [None, [], "text", 1, {"transcript_path": 1}, {"transcript_path": "relative"},
                                     {"transcript_path": "/a\0b"}, {"transcript_path": "/a\ud800b"}])
def test_an_odd_payload(payload: object, tmp_path: Path) -> None:
    inp = _machine(tmp_path, {".claude.json": "{}", ".claude/projects": None})
    hook = account_of_hook(inp, payload)
    assert (hook.account, hook.reason) == (None, "unknown_path")


class _Moving(OsFs):
    """Moves something aside before one look at a path, at the given call to `stat` or `lstat` of it."""

    def __init__(self, path: str, at: int) -> None:
        super().__init__()
        self.path, self.at, self.looks = path, at, 0

    def _look(self, path: str) -> None:
        if path == self.path:
            self.looks += 1
            if self.looks == self.at:
                os.rename(path, path + ".aside")

    def lstat(self, path: str):  # type: ignore[no-untyped-def]
        self._look(path)
        return super().lstat(path)

    def stat(self, path: str):  # type: ignore[no-untyped-def]
        self._look(path)
        return super().stat(path)


@pytest.mark.parametrize("gone", [("projects",), ("projects", "-p")])
def test_projects_that_vanish(gone: tuple[str, ...], tmp_path: Path) -> None:
    """A project folder, or all of `projects`, that goes away between two looks may be back in a moment."""
    inp = _machine(tmp_path, {".claude.json": "{}", ".claude/projects/-p/s-1.jsonl": "{}\n"})
    path = os.path.join(inp.home, ".claude", *gone)
    seen = False
    for at in range(1, 9):  # which look it is does not matter: one of them is after the transcript was seen
        code = found = None
        try:
            found = find_session(replace(inp, fs=_Moving(path, at)), "s-1")
        except MultiAccountError as error:
            code = (error.code, error.path)
        if not os.path.exists(path + ".aside"):
            break  # no look so late
        os.rename(path + ".aside", path)
        # no session, and nothing says that it was not looked for, would be wrong
        assert found is not None or code is not None, f"at look {at}"
        seen = seen or code == ("IO_ERROR", path)
    assert seen


def test_on_with_a_relative_path(tmp_path: Path) -> None:
    inp = _machine(tmp_path, {".claude.json": "{}", ".claude/projects/-p/s-1.jsonl": "{}\n"})
    current = detect(inp).current
    assert current is not None
    with pytest.raises(MultiAccountError) as raised:
        find_session(inp, "s-1", on=replace(current, config_dir=".claude"))
    assert raised.value.code == "INVALID_ENTRY"


def test_no_resume_where_nobody_looks(tmp_path: Path) -> None:
    """An account whose settings lead elsewhere does not resume what is still in its own directory."""
    inp = _machine(tmp_path, {".claude.json": "{}", ".claude/projects/-p/s-1.jsonl": "{}\n", "s/.claude.json": "{}"})
    found = find_session(inp, "s-1")
    assert found is not None
    settings = {"env": {"CLAUDE_CONFIG_DIR": os.path.join(inp.home, "s")}}
    Path(inp.home, ".claude", "settings.json").write_text(json.dumps(settings), "utf-8")
    assert organizations_of(inp, found.session, found.account).resume is None


@pytest.mark.parametrize("ref", ["work", "work:a/b", ":s-1"])
def test_a_bad_reference_is_named(ref: str) -> None:
    with pytest.raises(MultiAccountError) as raised:
        parse_session_ref(ref)
    assert raised.value.code == "INVALID_SESSION_REF"
    assert repr(ref) in str(raised.value) and "<account>:<session-id>" in str(raised.value)
