"""B2: who is signed in, by Claude Code's own ids. An account name is only a local alias."""

from __future__ import annotations

import re
from typing import Any

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Login, Resolution

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")


def login_of(account_uuid: object, organization_uuid: object) -> Login | None:
    """The login of two ids as read, None when either is missing or not usable."""
    for v in (account_uuid, organization_uuid):
        if not isinstance(v, str) or not _ID.fullmatch(v):
            return None
    return Login(account_uuid, organization_uuid)  # type: ignore[arg-type]


def login_key(login: Login) -> str:
    """Names the files kept per login. The ids cannot contain a dot."""
    return f"{login.account_uuid}.{login.organization_uuid}"


def config_login(config: Any) -> Login | None:
    """The login in a parsed global config."""
    o = config.get("oauthAccount") if isinstance(config, dict) else None
    return login_of(o.get("accountUuid"), o.get("organizationUuid")) if isinstance(o, dict) else None


def account_login(ctx: Context, name: str) -> Login | None:
    """The login of an account that has passed the gate."""
    return config_login(ctx.read_json(ctx.global_config_path(name)))


@io_errors
def login(inp: Inputs, name: str) -> Login | None:
    """Who is signed in to the account `name`; None when nobody is or it uses an API key.

    Compare logins, not names: a name is only a local alias.
    """
    ctx = Context(inp)
    ctx.gate(name)
    return account_login(ctx, name)


@io_errors
def login_for(inp: Inputs, resolution: Resolution) -> Login | None:
    """Like `login` but for a `resolve()` result, reading its `global_config`."""
    if resolution.global_config is None:
        return None
    return config_login(Context(inp).read_json(resolution.global_config))


@io_errors
def accounts_with_login(inp: Inputs, wanted: Login) -> list[str]:
    """Turns a login back into names, `default` first, then by name. Several directories can hold one
    login. A login without two usable ids is `INVALID_ENTRY`."""
    if not isinstance(wanted, Login) or login_of(wanted.account_uuid, wanted.organization_uuid) is None:
        raise MultiAccountError(E.INVALID_ENTRY, "invalid login")
    ctx = Context(inp)
    return [e.name for e in ctx.primaries() if account_login(ctx, e.name) == wanted]
