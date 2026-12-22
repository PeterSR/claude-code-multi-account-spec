"""What no shared case can show: values and failures that a case cannot hold, and rare ones."""

from __future__ import annotations

import errno
import json
import os
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

if sys.platform != "win32":
    import fcntl

from claude_code_multi_account import (
    FixedClock,
    FsError,
    Inputs,
    LimitEntry,
    Login,
    MemoryFs,
    MultiAccountError,
    OsFs,
    Usage,
    UsageReport,
    add_alias,
    available,
    available_at,
    claim,
    create,
    credential_locations,
    env,
    hops_of,
    limit_from_usage,
    mark_limited,
    move_session,
    publish_usage,
    resolve,
    slot,
    spec_file,
    update_spec_file,
)

NOW = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
SESSION = "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
SPEC = ".claude-code-multi-account.json"
ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ENTRY = LimitEntry("five_hour", None, "2099-01-01T00:00:00Z")
posix = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX")


def login(account: str) -> str:
    return json.dumps({"oauthAccount": {"accountUuid": account, "organizationUuid": ORG}})


@pytest.fixture()
def home(tmp_path: Path) -> Path:
    for name, account in (("work", "11111111"), ("two", "22222222")):
        (tmp_path / f".claude-{name}" / "projects" / "-x").mkdir(parents=True)
        (tmp_path / f".claude-{name}" / ".claude.json").write_text(login(account))
    return tmp_path


def inputs(home: Path, platform: str = "linux") -> Inputs:
    return Inputs(env={}, cwd=str(home), home=str(home), platform=platform, fs=OsFs(), clock=FixedClock(NOW))


def code_of(call: Callable[[], object]) -> str:
    with pytest.raises(MultiAccountError) as err:
        call()
    return err.value.code


def limits_file(home: Path) -> Path:
    mark_limited(inputs(home), "work", ENTRY)
    [path] = (home / ".local" / "state" / "claude-code-multi-account" / "limits").iterdir()
    return path


# ----- AP-1: NaN and Infinity never reach a file


@pytest.mark.parametrize("number", ["1e999", "-1e999", "1.5E+400"])
def test_a_number_that_no_float_holds_stays_in_the_spec_file(home: Path, number: str) -> None:
    path = home / ".claude-work" / SPEC
    path.write_text('{"version":1,"x":%s,"y":[{"z":%s}]}' % (number, number))
    inp = inputs(home)
    claim(inp, "work", "/a")
    data = update_spec_file(inp, "work", {"priority": 2})
    again = spec_file(inp, "work")
    assert again is not None and again["directories"] == ["/a"] and again["x"] == data["x"]
    assert path.read_text().count(number) == 2 and "Infinity" not in path.read_text()
    # given back as it was read, it is still the number of the file
    update_spec_file(inp, "work", {"x": again["x"]})
    assert path.read_text().count(number) == 2


def test_a_number_that_no_float_holds_stays_in_the_limits_file(home: Path) -> None:
    path = limits_file(home)
    path.write_text(path.read_text().replace('"version": 1', '"version": 1, "x": 1e999'))
    mark_limited(inputs(home), "work", LimitEntry("seven_day", None, "2099-01-02T00:00:00Z"))
    assert "1e999" in path.read_text() and "Infinity" not in path.read_text()
    assert not available(inputs(home), "work")


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), [1.0, {"a": float("-inf")}], {1, 2}, b"x", NOW, 10**5000, object()],
    ids=["nan", "inf", "nested", "set", "bytes", "datetime", "huge int", "object"],
)
def test_a_patch_that_is_no_json_is_refused(home: Path, value: object) -> None:
    path = home / ".claude-work" / SPEC
    path.write_text('{"version":1}')
    assert code_of(lambda: update_spec_file(inputs(home), "work", {"k": value})) == "INVALID_ENTRY"
    assert path.read_text() == '{"version":1}'


def test_a_circular_patch_is_refused(home: Path) -> None:
    value: list[Any] = []
    value.append(value)
    patch: dict[str, Any] = {}
    patch["self"] = patch
    for bad in ({"k": value}, patch):
        assert code_of(lambda: update_spec_file(inputs(home), "work", bad)) == "INVALID_ENTRY"
    assert not (home / ".claude-work" / SPEC).exists()


@pytest.mark.parametrize("amount", [float("inf"), float("nan"), 10**400], ids=["inf", "nan", "huge int"])
def test_a_report_with_an_amount_that_no_float_holds_is_refused(home: Path, amount: float) -> None:
    report = UsageReport("t", "2026-10-07T12:00:00Z", {"five_hour": {"utilization": amount}}, [])
    assert code_of(lambda: publish_usage(inputs(home), Login("11111111", ORG), report)) == "INVALID_ENTRY"


# ----- AP-2: every call to the system gives the errors of the library


def _fail(monkeypatch: pytest.MonkeyPatch, name: str, writes_only: bool = False) -> None:
    real = getattr(os, name)

    def failing(*args: Any) -> None:
        if name == "close":
            real(*args)
        raise OSError(errno.ENOSPC, "no space")

    def failing_for_a_writer(fd: int) -> None:
        # a read that fails is a file that cannot be read, which is another error
        writes = fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY
        real(fd)
        if writes:
            raise OSError(errno.ENOSPC, "no space")

    monkeypatch.setattr(os, name, failing_for_a_writer if writes_only and name == "close" else failing)


@posix
@pytest.mark.parametrize("name", ["fsync", "fchmod", "close"])
def test_a_failing_call_of_a_write_is_io_error(home: Path, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    mac = inputs(home, "darwin")
    create(mac, "a1")
    calls: list[Callable[[], object]] = [
        lambda: claim(inputs(home), "work", "/a"),
        lambda: mark_limited(inputs(home), "work", ENTRY),
        lambda: create(inputs(home), "new"),
        lambda: add_alias(mac, "a1", "a2"),
    ]
    for call in calls:
        with monkeypatch.context() as patched:
            _fail(patched, name, writes_only=True)
            assert code_of(call) == "IO_ERROR"
    assert not list(home.glob("Library/Application Support/claude-code-multi-account/aliases/a2"))
    add_alias(mac, "a1", "a2")


def test_a_failing_close_of_a_read_is_an_fs_error(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patched:
        _fail(patched, "close")
        with pytest.raises(FsError):
            OsFs().read_file(str(home / ".claude-work" / ".claude.json"))


# ----- AP-3: a lone surrogate


@posix
def test_a_move_with_a_lone_surrogate_in_the_login_is_recorded(home: Path) -> None:
    (home / ".claude-work" / "projects" / "-x" / f"{SESSION}.jsonl").write_text('{"cwd":"/x"}\n')
    (home / ".claude-two" / ".claude.json").write_text(login("\ud800"))
    result = move_session(inputs(home), f"work:{SESSION}", "two")
    assert result.hop["to"]["accountUuid"] == "\ud800"
    [hop] = hops_of(inputs(home), f"work:{SESSION}")
    assert hop["to"]["accountUuid"] == "\ud800"


def test_a_report_with_a_lone_surrogate_is_written(home: Path) -> None:
    report = UsageReport("a\ud800æ", "2026-10-07T12:00:00Z", {"w\udfff": {"utilization": 1}}, [])
    data = Path(publish_usage(inputs(home), Login("11111111", ORG), report)).read_bytes()
    assert "a\\ud800æ".encode() in data and b"w\\udfff" in data
    assert json.loads(data)["source"] == "a\ud800æ"


def test_a_lone_surrogate_in_a_config_dir_has_a_keychain_item() -> None:
    fs = MemoryFs({"/h": {"type": "dir"}}, platform="darwin", case_insensitive=True, now=NOW)
    inp = Inputs(env={"CLAUDE_CONFIG_DIR": "/h/\ud800"}, cwd="/h", home="/h", platform="darwin", fs=fs)
    r = resolve(inp)
    assert r is not None and credential_locations(inp, r)[0].keychain is not None


# ----- AP-4: UTF-16LE with an odd number of bytes


@posix
def test_an_odd_last_byte_of_utf_16_is_dropped(home: Path) -> None:
    text = json.dumps({"env": {"ANTHROPIC_API_KEY": "k"}})
    (home / ".claude-work" / "settings.json").write_bytes(b"\xff\xfe" + text.encode("utf-16-le") + b"\n")
    assert env(inputs(home), "work").overridden_by == ["ANTHROPIC_API_KEY"]


# ----- AP-5: credentials that cannot be looked at


class _NoLook(MemoryFs):
    code = "EACCES"

    def lstat(self, path: str) -> Any:
        if path.endswith("/.credentials.json"):
            raise FsError(self.code, path)
        return super().lstat(path)


@pytest.mark.parametrize("code", ["EACCES", "EIO"])
def test_credentials_that_cannot_be_looked_at_leave_the_slot(code: str) -> None:
    fs = _NoLook(
        {
            "/h/.claude-work/.claude.json": {"type": "file", "content": login("11111111")},
            "/h/.claude": {"type": "symlink", "target": "/h/.claude-work"},
            "/h/.claude.json": {"type": "symlink", "target": "/h/.claude-work/.claude.json"},
        },
        platform="linux", case_insensitive=False, now=NOW,
    )
    fs.code = code
    inp = Inputs(env={}, cwd="/h", home="/h", platform="linux", fs=fs)
    assert slot(inp).state == "managed"


# ----- AP-8: a time past the year 9999 in UTC


@pytest.mark.parametrize(
    "until, when",
    [
        ("9999-12-31T23:59:59-14:00", "10000-01-01T13:59:59Z"),
        ("9999-12-31T23:59:59.5-00:01", "10000-01-01T00:00:59.500Z"),
        ("9999-12-31T23:59:59Z", "9999-12-31T23:59:59Z"),
    ],
)
def test_available_at_past_the_year_9999(home: Path, until: str, when: str) -> None:
    mark_limited(inputs(home), "work", LimitEntry("five_hour", None, until))
    assert available_at(inputs(home), "work") == when
    assert not available(inputs(home), "work")


def test_a_reported_limit_past_the_year_9999() -> None:
    row = {"kind": "session", "scopeKey": None, "percent": 100, "resetsAt": "9999-12-31T23:59:59-14:00"}
    usage = Usage(source="x", fetched_at=None, data={}, windows={}, stale=False, limits=[row])
    assert [e.until for e in limit_from_usage(usage, NOW)] == ["10000-01-01T13:59:59Z"]
