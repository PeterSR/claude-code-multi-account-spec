"""B1 OS directories: where Part B keeps records that span accounts. Pure."""

from __future__ import annotations

from .inputs import Inputs
from .models import OsDirs
from .nfc import nfc
from .paths import PathOps

_NAME = "claude-code-multi-account"


def os_dirs(inp: Inputs) -> OsDirs:
    """`{config, state}` for `inp.platform` (B1, "OS directories").

    A variable (`XDG_CONFIG_HOME`, `XDG_STATE_HOME`, `APPDATA`, `LOCALAPPDATA`) is used only when it
    is set, non-empty and absolute for the platform; otherwise the fallback under `inp.home` applies.
    macOS ignores the variables. Joined with the platform's path join and normalised to NFC. Pure.
    """
    p = PathOps(inp.platform)

    def pick(variable: str, *fallback: str) -> str:
        v = inp.env.get(variable)
        base = v if v and p.is_abs(v) else p.join(inp.home, *fallback)
        return nfc(p.join(base, _NAME))

    if inp.platform == "darwin":
        d = nfc(p.join(inp.home, "Library", "Application Support", _NAME))
        return OsDirs(d, d)
    if inp.platform == "win32":
        return OsDirs(pick("APPDATA", "AppData", "Roaming"), pick("LOCALAPPDATA", "AppData", "Local"))
    return OsDirs(pick("XDG_CONFIG_HOME", ".config"), pick("XDG_STATE_HOME", ".local", "state"))
