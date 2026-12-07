"""Scheduling with response verification and duplicate protection."""
from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from utils.config import Config
from utils.jalali import format_datetime

from .client import ShadError, describe_error
from .messages import check_response, fetch_scheduled, find_key

SEND_TIMEOUT = 45  # seconds


class DuplicateError(ShadError):
    pass


@dataclass
class ScheduleResult:
    message_id: Optional[str]
    verified_in_list: bool
    note: str = ""


def fingerprint(guid: str, text: str, when: datetime) -> str:
    raw = f"{guid}|{int(when.timestamp())}|{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def is_duplicate(config: Config, guid: str, text: str, when: datetime) -> bool:
    return config.has_fingerprint(fingerprint(guid, text, when))


async def schedule_message(client: Any, config: Config, guid: str, text: str,
                           when: datetime, allow_duplicate: bool = False) -> ScheduleResult:
    """Schedule ``text`` (sent unmodified). Success is reported only after API confirmation."""
    if not text or not text.strip():
        raise ShadError("متن پیام خالی است.")
    if when.tzinfo is None:
        raise ShadError("زمان باید دارای منطقهٔ زمانی باشد.")
    fp = fingerprint(guid, text, when)
    if not allow_duplicate and config.has_fingerprint(fp):
        raise DuplicateError("همین پیام برای همین زمان قبلاً زمان‌بندی شده است.")

    try:
        resp = await asyncio.wait_for(
            client.send_message(chat=guid, text=text, schedule_time=when), SEND_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise ShadError("پاسخی از سرور نرسید. ممکن است پیام ثبت شده باشد؛ "
                        "قبل از تلاش دوباره، گزینهٔ ۳ را بررسی کنید.") from exc
    except Exception as exc:
        raise ShadError(f"ثبت پیام ناموفق بود ({describe_error(exc)}).") from exc

    resp = check_response(resp)  # raises if the server rejected / returned garbage
    message_id = find_key(resp, "message_id")
    message_id = str(message_id) if message_id is not None else None

    # Cross-check with the server's scheduled list.
    verified, note = False, ""
    try:
        for m in await fetch_scheduled(client, guid):
            same_time = m.when is not None and abs(m.when.timestamp() - when.timestamp()) < 120
            if (message_id and m.message_id == message_id) or (m.text == text and same_time):
                verified, message_id = True, message_id or m.message_id
                break
        if not verified:
            note = "سرور درخواست را پذیرفت اما پیام هنوز در فهرست دیده نشد؛ گزینهٔ ۳ را بررسی کنید."
    except ShadError:
        note = "درخواست پذیرفته شد اما بررسی فهرست انجام نشد."

    config.add_fingerprint(fp, when.timestamp())
    config.add_history({
        "message_id": message_id, "group_guid": guid, "when": format_datetime(when),
        "when_ts": when.timestamp(), "preview": text[:60], "verified": verified,
    })
    return ScheduleResult(message_id, verified, note)
