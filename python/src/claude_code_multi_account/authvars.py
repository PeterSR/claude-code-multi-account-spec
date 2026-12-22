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


def applies(key: str, value: str | None) -> bool:
    """A non-empty value, and for the `CLAUDE_CODE_USE_*` variables also a word for yes."""
    if not value:
        return False
    return value.strip().lower() in TRUTHY if key in USE_VARS else True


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
        return data[2:].decode("utf-16-le", "replace").encode("utf-8")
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
    return helper or any(k in env and applies(k, settings_text(env[k])) for k in AUTH_VARS)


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
