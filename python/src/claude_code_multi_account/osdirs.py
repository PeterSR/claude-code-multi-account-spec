"""B1 OS directories: where Part B keeps records that span accounts. Pure."""

from __future__ import annotations

from .inputs import Inputs
from .models import OsDirs
from .nfc import nfc
from .paths import PathOps

OS_DIRS_NAME = "claude-code-multi-account"


def os_dirs(inp: Inputs) -> OsDirs:
    """`{config, state, data}` for `inp.platform` (B1, "OS directories"); `data` holds the managed homes (A2).

    A variable (`XDG_CONFIG_HOME`, `XDG_STATE_HOME`, `XDG_DATA_HOME`, `APPDATA`, `LOCALAPPDATA`) is used only when it
    is set, non-empty and absolute for the platform; otherwise the fallback under `inp.home` applies.
    macOS ignores the variables. Joined with the platform's path join and normalised to NFC. Pure.
    """
    p = PathOps(inp.platform)

    def pick(variable: str, *fallback: str) -> str:
        v = inp.env.get(variable)
        base = v if v and p.is_abs(v) else p.join(inp.home, *fallback)
        return nfc(p.join(base, OS_DIRS_NAME))

    if inp.platform == "darwin":
        d = nfc(p.join(inp.home, "Library", "Application Support", OS_DIRS_NAME))
        # no space in this one: hooks and other commands get paths inside a home
        return OsDirs(d, d, nfc(p.join(inp.home, ".local", "share", OS_DIRS_NAME)))
    if inp.platform == "win32":
        local = pick("LOCALAPPDATA", "AppData", "Local")
        return OsDirs(pick("APPDATA", "AppData", "Roaming"), local, local)
    return OsDirs(
        pick("XDG_CONFIG_HOME", ".config"), pick("XDG_STATE_HOME", ".local", "state"), pick("XDG_DATA_HOME", ".local", "share")
    )
