"""A4 step 1: map a `CLAUDE_CONFIG_DIR` value to an account."""

from __future__ import annotations

from . import errors as E
from .context import Context
from .fs import FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import ConfigDirMapping, SpecWarning
from .paths import fold, nfc

# (account, canonical, reason)
_Mapped = tuple[str | None, bool, str | None]


def map_config_dir_in(ctx: Context, value: str) -> _Mapped:
    """The mapping table. Rows 1 to 4 range over ok named accounts, 5 and 6 add `default`. The account is None for
    `foreign`."""
    entries = ctx.entries()
    named = [e for e in entries if e.name != "default" and e.state == "ok"]
    for e in named:
        if value == e.dir:
            return e.name, True, None
    if not ctx.P.is_abs(value):
        return None, False, "foreign"
    norm = nfc(ctx.P.normalize(value))
    for e in named:  # `~/.claude-<alias>` of a managed home: a path that is not the home's own
        alias = ctx.canonical(e.name)
        if e.home is not None and (norm == alias or (ctx.case_insensitive and fold(norm) == fold(alias))):
            return e.name, False, "alias-path"
    for e in named:
        if norm == e.dir:
            return e.name, False, "not-normalized"
    if ctx.case_insensitive:
        for e in named:
            if fold(norm) == fold(e.dir):
                return e.name, False, "case-mismatch"
    if norm == ctx.config_home("default"):
        return "default", False, "default-via-config-dir"
    try:
        target = ctx.fs.realpath(value)
    except FsError:
        target = None
    if target is not None:
        for e in [*named, *(d for d in entries[:1] if d.state == "ok")]:
            try:
                if ctx.fs.realpath(e.dir) == target:
                    return e.name, False, "resolved-target"
            except FsError:
                continue
    home = ctx.managed_home(norm)
    if home is not None and ctx.dir_state(norm) == "ok":  # a managed home that no name leads to
        ctx.extra(home, norm)
        return home, value == norm, None if value == norm else "not-normalized"
    return None, False, "foreign"


@io_errors
def map_config_dir(inp: Inputs, value: str) -> ConfigDirMapping:
    """Map a `CLAUDE_CONFIG_DIR` value to an account, with the reason when not canonical."""
    account, canonical, reason = map_config_dir_in(Context(inp), value)
    warnings = [] if canonical else [SpecWarning(E.NON_CANONICAL_CONFIG_DIR)]
    return ConfigDirMapping(account, canonical, reason, warnings)
