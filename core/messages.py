"""Scheduled-message retrieval, cancellation and immediate sending.

NOTE: The exact field names inside get_scheduled_messages() items were not
verified (only the top-level "messages" list was). Parsing is therefore
defensive and tries several likely keys.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from utils.jalali import timestamp_to_datetime

from .client import ShadError, describe_error

OK_STATUSES = {"OK", "SUCCESS"}


@dataclass
class ScheduledMessage:
    message_id: str
    text: str
    when: Optional[datetime]
    status: str = "زمان‌بندی‌شده"
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)


def as_dict(obj: Any) -> Any:
    if isinstance(obj, dict):
        return obj
    to_dict = getattr(obj, "to_dict", None)
    return to_dict() if callable(to_dict) else obj


def find_key(obj: Any, key: str) -> Any:
    """Recursively find the first value stored under ``key``."""
    obj = as_dict(obj)
    if isinstance(obj, dict):
        if key in obj and obj[key] not in (None, ""):
            return obj[key]
        for value in obj.values():
            found = find_key(value, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_key(value, key)
            if found is not None:
                return found
    return None


def check_response(resp: Any) -> Dict[str, Any]:
    """Raise ShadError unless the API response looks like a success."""
    resp = as_dict(resp)
    if not isinstance(resp, dict) or not resp:
        raise ShadError("پاسخ سرور خالی یا نامعتبر بود؛ موفقیت تأیید نشد.")
    status = resp.get("status")
    if status is not None and str(status).upper() not in OK_STATUSES:
        detail = resp.get("status_det") or resp.get("message") or ""
        raise ShadError(f"سرور درخواست را رد کرد (status={status} {detail}).")
    return resp


def parse_scheduled(response: Any) -> List[ScheduledMessage]:
    response = check_response(response)
    items = response.get("messages")
    if items is None:
        return []
    if not isinstance(items, list):
        raise ShadError("ساختار پیام‌های زمان‌بندی‌شده نامعتبر است.")
    result: List[ScheduledMessage] = []
    for raw in items:
        item = as_dict(raw)
        if not isinstance(item, dict):
            continue
        mid = find_key(item, "message_id") or find_key(item, "id")
        if mid is None:
            continue
        text = item.get("text")
        if text is None:
            text = find_key(item, "text") or ""
        ts = (item.get("schedule_time") or item.get("time") or item.get("send_time")
              or find_key(item, "schedule_time") or find_key(item, "time"))
        status = item.get("status") or item.get("state") or "زمان‌بندی‌شده"
        result.append(ScheduledMessage(str(mid), str(text), timestamp_to_datetime(ts),
                                       str(status), item))
    result.sort(key=lambda m: m.when.timestamp() if m.when else float("inf"))
    return result


async def fetch_scheduled(client: Any, guid: str) -> List[ScheduledMessage]:
    try:
        response = await client.get_scheduled_messages(chat=guid)
    except Exception as exc:
        raise ShadError(f"دریافت پیام‌های زمان‌بندی‌شده ناموفق بود ({describe_error(exc)}).") from exc
    return parse_scheduled(response)


async def cancel_scheduled(client: Any, guid: str, message_id: str) -> None:
    try:
        resp = await client.delete_message(chat=guid, message_id=message_id, type="Scheduled")
    except Exception as exc:
        raise ShadError(f"لغو پیام ناموفق بود ({describe_error(exc)}).") from exc
    check_response(resp)


async def send_now(client: Any, guid: str, message_id: str) -> None:
    try:
        resp = await client.send_now_scheduled_message(chat=guid, message_id=message_id)
    except Exception as exc:
        raise ShadError(f"ارسال فوری ناموفق بود ({describe_error(exc)}).") from exc
    check_response(resp)
