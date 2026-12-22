"""The variables and settings that make Claude Code use something else than the login."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import errors as E
from .jsonio import parse_json
from .models import SpecWarning

if TYPE_CHECKING:
    from .context import Context

PLAIN_AUTH_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
USE_VARS = (  # the switches for another provider
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
)
AUTH_VARS = PLAIN_AUTH_VARS + USE_VARS + ("ANTHROPIC_PROFILE",)
TRUTHY = ("1", "true", "yes", "on")
# what JavaScript trims; `str.strip()` also takes U+001C to U+001F and U+0085, and leaves U+FEFF
BLANKS = "\t\n\v\f\r \u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
MOVES_CREDENTIALS = "CLAUDE_SECURESTORAGE_CONFIG_DIR"


def applies(key: str, value: str | None) -> bool:
    """A value that is not only blanks, and for the `CLAUDE_CODE_USE_*` variables a word for yes."""
    trimmed = (value or "").strip(BLANKS)
    return trimmed.lower() in TRUTHY if key in USE_VARS else trimmed != ""


def settings_text(value: object) -> str:
    """A value in the `env` object of a `settings.json` as Claude Code puts it in its environment, which is what
    JavaScript makes of it. Only whether it is empty or a word for yes counts, so every number but 1 is "0"."""
    if isinstance(value, list):  # joined with ",", None as "". Not recursive, since a file can nest deeply
        parts: list[str] = []
        todo: list[object] = [value]
        while todo:
            item = todo.pop()
            if isinstance(item, list) and item:
                todo += reversed(item)
            else:
                parts.append("" if item is None or isinstance(item, list) else settings_text(item))
        return ",".join(parts)
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    if isinstance(value, bool):  # before the numbers: True == 1
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return "1" if value == 1 else "0"
    return "[object Object]"


def _decoded(data: bytes) -> bytes:
    """A `settings.json` as Claude Code decodes it: UTF-16LE or UTF-8 by its byte order mark, and with a replacement
    for what is not valid. Gives UTF-8."""
    if data.startswith(b"\xff\xfe"):
        units = data[2 : len(data) // 2 * 2]  # Claude Code drops an odd last byte
        return units.decode("utf-16-le", "replace").encode("utf-8")
    return data.removeprefix(b"\xef\xbb\xbf").decode("utf-8", "replace").encode("utf-8")


def _read_settings(ctx: Context, path: str) -> tuple[dict[str, object], bool]:
    data = ctx.read_regular(path)
    if data is None:
        return {}, False
    try:
        # as floats, since an integer with thousands of digits is otherwise an error
        settings = parse_json(_decoded(data), parse_int=float)
    except ValueError:
        return {}, False
    if not isinstance(settings, dict):
        return {}, False
    block, helper = settings.get("env"), settings.get("apiKeyHelper")
    # one of these with another type, null too, makes Claude Code ignore the whole file
    if "env" in settings and not isinstance(block, dict) or "apiKeyHelper" in settings and not isinstance(helper, str):
        return {}, False
    return block or {}, bool(helper)


def settings_env(ctx: Context, config_home: str | None) -> tuple[dict[str, object], bool]:
    """The `env` object of the `settings.json` in an absolute config home, with its values as in the file (see
    `settings_text`), and whether it has an `apiKeyHelper`. A file that Claude Code does not use gives nothing."""
    if not config_home or not ctx.P.is_abs(config_home):
        return {}, False
    if config_home not in ctx.settings:  # once in an operation
        ctx.settings[config_home] = _read_settings(ctx, ctx.P.join(config_home, "settings.json"))
    return ctx.settings[config_home]


def settings_replace_login(ctx: Context, config_home: str) -> bool:
    """Whether the account's own `settings.json` makes Claude Code use something else than the login. Unlike
    a variable, that holds for every program that asks."""
    env, helper = settings_env(ctx, config_home)
    if helper or settings_move_credentials(ctx, config_home)[0]:
        return True
    return any(k in env and applies(k, settings_text(env[k])) for k in AUTH_VARS)


def settings_move_credentials(ctx: Context, config_home: str | None) -> tuple[bool, bool]:
    """Whether the settings of a config home make Claude Code use the credentials of another directory, and whether
    they say anything about it. Empty means that of `default`, and only blanks count as not there."""
    env = settings_env(ctx, config_home)[0]
    if not config_home or MOVES_CREDENTIALS not in env:
        return False, False
    to = settings_text(env[MOVES_CREDENTIALS])
    if to == "":
        to = ctx.config_home("default")
    elif not to.strip(BLANKS):
        return False, False
    return not ctx.P.is_abs(to) or ctx.key(to) != ctx.key(config_home), True


def redirect_warnings(ctx: Context, config_dir: str) -> list[SpecWarning]:
    """`CONFIG_DIR_REDIRECTED` when the settings of an account set `CLAUDE_CONFIG_DIR`, so that its sessions are
    elsewhere (A1)."""
    env = settings_env(ctx, config_dir)[0]
    if "CLAUDE_CONFIG_DIR" not in env:
        return []
    value = env["CLAUDE_CONFIG_DIR"]
    text = settings_text(value)
    if not text or (ctx.P.is_abs(text) and ctx.key(text) == ctx.key(config_dir)):
        return []
    path = ctx.P.join(config_dir, "settings.json")
    return [SpecWarning(E.CONFIG_DIR_REDIRECTED, path, target=value if isinstance(value, str) else None)]
