"""Explicit inputs to every operation, and the one wrapper that fills them from the process."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from .fs import Fs, FsError
from .paths import fold
from .timeutil import Clock

if TYPE_CHECKING:
    from .models import UsageLogin, UsageReport


@dataclass(frozen=True)
class ProcessInfo:
    """One entry of the process table.

    `proc_start` is Claude Code's `procStart` string (Linux and other POSIX), `proc_start_ft` its
    Windows `procStartFt`. `pid_domain` is the domain the pid belongs to. `lookup_error` marks a lookup
    that failed (error or timeout): the process may or may not exist, so the session is `unknown`.
    """

    pid_domain: str
    proc_start: str | None = None
    proc_start_ft: str | None = None
    lookup_error: bool = False


class ProcessTable(Protocol):
    """Process table seam (B3): look up a pid, or None when no such process exists.

    For `account_of_process` a table may also have `environ(pid) -> Mapping[str, str] | None`: the environment that a
    process was started with, None when it cannot be read, also when the process sees other files than the caller.
    """

    def lookup(self, pid: int) -> ProcessInfo | None: ...


class EmptyProcessTable:
    """A process table with no processes."""

    def lookup(self, pid: int) -> ProcessInfo | None:
        return None


@dataclass(frozen=True)
class ResolveOptions:
    """A4 options."""

    trust_repo_markers: bool = False
    ignore_hook_env: bool = False
    ceiling_dirs: Sequence[str] = ()


@dataclass(frozen=True)
class Inputs:
    """Everything an operation may look at. Nothing is read from process globals.

    `cwd` is the physical working directory, None when it is gone. `platform` is `linux`, `darwin` or `win32`. `clock` is needed by write operations,
    `processes` by B3. `case_insensitive` says whether the filesystem folds case.
    `user_name` (B1) and `can_create_symlinks` (B7) stand for the OS user database and a symlink
    probe, which `from_process` fills. `lock_wait` bounds, in seconds, how long a write waits for
    a held lock before giving up with `LOCK_BUSY` (0 means fail at once). `usage_source` is this
    program's own usage provider (B2), asked first by `usage`. `home_id` gives the id of a new managed home
    (A2); without it the id is random, and tests can set it.
    """

    env: Mapping[str, str]
    cwd: str | None
    home: str
    platform: str
    fs: Fs
    clock: Clock | None = None
    processes: ProcessTable = field(default_factory=EmptyProcessTable)
    caller_pid_domain: str = "host-1"
    reserved: Sequence[str] | None = None
    user_name: str | None = None
    can_create_symlinks: bool = True
    case_insensitive: bool = False
    lock_wait: float = 0.0
    usage_source: Callable[[UsageLogin], UsageReport | None] | None = None
    home_id: Callable[[], str] | None = None
    temp_suffix: Callable[[], str] | None = None  # "<pid>.<12 hex>" of the names beside a destination, for tests


def platform_name() -> str:
    """`linux`, `darwin` or `win32` for the running interpreter."""
    if sys.platform.startswith("win"):
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


# The variables that the library reads, as they are usually spelled.
_READ_VARIABLES = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "APPDATA", "CLAUDECODE",
    "CLAUDE_CODE_CUSTOM_OAUTH_URL", "CLAUDE_CODE_FORCE_WINDOWS_CREDMAN", "CLAUDE_CODE_MULTI_ACCOUNT",
    "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_ANTHROPIC_AWS",
    "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CONFIG_DIR", "CLAUDE_SECURESTORAGE_CONFIG_DIR",
    "LOCALAPPDATA", "USER", "USERPROFILE", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
)


def _usual_spelling(env: Mapping[str, str]) -> dict[str, str]:
    """Windows finds a variable whatever its case, and a copy of the environment does not. Gives the variables that
    the library reads their usual spelling. Of several spellings the usual one wins, then the first. Case is that of
    ASCII letters, so `key.upper()` would be too much."""
    out = dict(env)
    usual = {fold(name): name for name in _READ_VARIABLES}
    for key, value in env.items():
        name = usual.get(fold(key))
        if name is not None and name != key:
            out.setdefault(name, value)
            del out[key]
    return out


def from_process(env: Mapping[str, str] | None = None) -> Inputs:
    """Build `Inputs` from the running process: environment, physical cwd, home, real FS and clock.

    The working directory is the physical one, never `$PWD`, and None when it has been deleted. The process table and
    the caller's pid domain follow Claude Code's formulas (SPEC B3), `can_create_symlinks` is found on Windows by
    creating and removing a file symlink in `$HOME` (elsewhere it is True), and `user_name` comes from the OS user
    database.
    """
    from .osfs import OsFs
    from .process import (
        OsProcessTable,
        os_pid_domain,
        os_user_home,
        os_user_name,
        probe_symlinks,
    )
    from .timeutil import SystemClock

    environ = dict(os.environ if env is None else env)
    platform = platform_name()
    if platform == "win32":
        environ = _usual_spelling(environ)
    home = environ.get("USERPROFILE" if platform == "win32" else "HOME")
    if not home:
        home = os_user_home()
    fs = OsFs()
    cwd: str | None
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = None
    else:
        try:
            cwd = fs.realpath(cwd)
        except FsError:
            pass
    return Inputs(
        env=environ,
        cwd=cwd,
        home=home,
        platform=platform,
        fs=fs,
        clock=SystemClock(),
        processes=OsProcessTable(platform),
        caller_pid_domain=os_pid_domain(platform),
        user_name=os_user_name(),
        can_create_symlinks=probe_symlinks(fs, home) if platform == "win32" else True,
        case_insensitive=platform in ("win32", "darwin"),
        lock_wait=2.0,
    )
