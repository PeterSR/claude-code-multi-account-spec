"""B2 login ids: pure helpers, kept apart so that discovery can use them without reading any file."""

from __future__ import annotations

import re
from typing import Any

from .models import Login

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")


def is_id(value: object) -> bool:
    """Whether a value fits the grammar for the ids of a login (SPEC 1)."""
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def login_of(account_uuid: object, organization_uuid: object) -> Login | None:
    """The login of two ids as read, None when either is missing or not usable."""
    for v in (account_uuid, organization_uuid):
        if not is_id(v):
            return None
    return Login(account_uuid, organization_uuid)  # type: ignore[arg-type]


def login_key(login: Login) -> str:
    """Names the files kept per login. The ids cannot contain a dot."""
    return f"{login.account_uuid}.{login.organization_uuid}"


def object_login(obj: Any) -> Login | None:
    """The login in an object that has `accountUuid` and `organizationUuid`, None for anything else."""
    return login_of(obj.get("accountUuid"), obj.get("organizationUuid")) if isinstance(obj, dict) else None


def config_login(config: Any) -> Login | None:
    """The login in a parsed global config."""
    return object_login(config.get("oauthAccount")) if isinstance(config, dict) else None
