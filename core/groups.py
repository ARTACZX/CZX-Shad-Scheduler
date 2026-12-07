"""Group discovery and permission checks."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List

from .client import ShadError, describe_error


@dataclass
class Group:
    title: str
    guid: str
    can_send: bool


def _to_dict(obj: Any) -> Any:
    if isinstance(obj, dict):
        return obj
    to_dict = getattr(obj, "to_dict", None)
    return to_dict() if callable(to_dict) else obj


def parse_groups(response: Any) -> List[Group]:
    """Extract groups from a get_chats response (list, or dict containing 'chats')."""
    response = _to_dict(response)
    if isinstance(response, dict):
        response = response.get("chats", [])
    if not isinstance(response, list):
        raise ShadError("پاسخ نامعتبر از سرور هنگام دریافت گروه‌ها.")
    groups: List[Group] = []
    for raw in response:
        chat = _to_dict(raw)
        if not isinstance(chat, dict):
            continue
        abs_obj = chat.get("abs_object")
        if not isinstance(abs_obj, dict) or abs_obj.get("type") != "Group":
            continue
        guid = chat.get("object_guid")
        if not guid:
            continue
        access = chat.get("access") or []
        groups.append(Group(
            title=str(abs_obj.get("title") or "(بدون نام)"),
            guid=str(guid),
            can_send="SendMessages" in access,
        ))
    groups.sort(key=lambda g: g.title.lower())
    return groups


async def fetch_groups(client: Any) -> List[Group]:
    try:
        response = await client.get_chats(all_pages=True)
    except Exception as exc:
        raise ShadError(f"دریافت گروه‌ها ناموفق بود ({describe_error(exc)}).") from exc
    return parse_groups(response)


async def verify_group_access(client: Any, guid: str) -> Group:
    """Re-check that the saved group is still reachable and sending is allowed."""
    for group in await fetch_groups(client):
        if group.guid == guid:
            if not group.can_send:
                raise ShadError("شما دیگر اجازهٔ ارسال پیام در این گروه را ندارید.")
            return group
    raise ShadError("گروه انتخاب‌شده پیدا نشد یا دسترسی به آن ممکن نیست. گروه را دوباره انتخاب کنید.")
