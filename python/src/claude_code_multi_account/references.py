"""A2 references: the forms in which an operation names an account. Pure, no filesystem."""

from __future__ import annotations

import re

from .paths import is_valid_name

_HOME_ID = re.compile(r"h\.[0-9a-f]{12}")
_UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def valid_home_id(text: object) -> bool:
    """The id of a managed home: `h.` and 12 lower-case hex digits."""
    return isinstance(text, str) and _HOME_ID.fullmatch(text) is not None


def account_ref(text: str) -> tuple[str, str | None] | None:
    """`(account uuid, organization uuid or None)` for `<uuid>` and `<uuid>.<uuid>`, else None."""
    account, dot, org = text.partition(".")
    if _UUID.fullmatch(account) is None or (dot and _UUID.fullmatch(org) is None):
        return None
    return account, (org if dot else None)


def valid_reference(text: object) -> bool:
    """Whether `text` has one of the forms of a reference: a name or `default`, a home id,
    `<accountUuid>.<organizationUuid>` or `<accountUuid>`."""
    return isinstance(text, str) and (is_valid_name(text) or valid_home_id(text) or account_ref(text) is not None)
