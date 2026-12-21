"""B2: who is signed in, by Claude Code's own ids. An account name is only a local alias."""

from __future__ import annotations

from .context import Context
from .inputs import Inputs
from .ioerr import io_errors
from .loginid import config_login
from .models import Login, Resolution


def account_login(ctx: Context, name: str) -> Login | None:
    """The login of an account that has passed the gate."""
    return config_login(ctx.read_json(ctx.global_config_path(name)))


@io_errors
def login(inp: Inputs, name: str) -> Login | None:
    """Who is signed in to the account `name`; None when nobody is or it uses an API key.

    Compare logins, not names: a name is only a local alias.
    """
    ctx = Context(inp)
    return account_login(ctx, ctx.gate(name).name)


@io_errors
def login_for(inp: Inputs, resolution: Resolution) -> Login | None:
    """Like `login` but for a `resolve()` result, reading its `global_config`."""
    if resolution.global_config is None:
        return None
    return config_login(Context(inp).read_json(resolution.global_config))
