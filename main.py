#!/usr/bin/env python3
"""CZX Shad Scheduler - Persian-friendly Shad scheduled-message manager for Termux."""
from __future__ import annotations

import asyncio
import sys

from core.client import ShadConnection, ShadError
from core.groups import fetch_groups, verify_group_access
from core.messages import ScheduledMessage, cancel_scheduled, fetch_scheduled, send_now
from core.scheduler import DuplicateError, is_duplicate, schedule_message
from utils import persian, terminal as t
from utils.config import Config
from utils.jalali import (build_schedule_datetime, format_date, format_datetime,
                          format_long, now_tehran)
from utils.terminal import UserAbort, ask_int, aask, confirm, say

MENU = [
    "1. انتخاب گروه",
    "2. زمان‌بندی پیام جدید",
    "3. مشاهده پیام‌های زمان‌بندی‌شده",
    "4. لغو پیام زمان‌بندی‌شده",
    "5. ارسال فوری پیام زمان‌بندی‌شده",
    "6. نمایش گروه انتخاب‌شده",
    "7. تنظیمات",
    "8. خروج",
]


class App:
    def __init__(self, config: Config, conn: ShadConnection):
        self.config = config
        self.conn = conn

    @property
    def client(self):
        return self.conn.client

    def need_group(self):
        group = self.config.selected_group
        if not group:
            t.warn("ابتدا یک گروه انتخاب کنید (گزینهٔ ۱).")
        return group

    # ---------- 1: select group ----------
    async def select_group(self):
        t.info("در حال دریافت گروه‌ها...")
        try:
            groups = await fetch_groups(self.client)
        except ShadError as exc:
            return t.err(str(exc))
        if not groups:
            return t.warn("هیچ گروهی پیدا نشد.")
        for i, g in enumerate(groups, 1):
            mark = "" if g.can_send else "  (بدون دسترسی ارسال)"
            say(f"{i}. {g.title}{mark}", None if g.can_send else "dim")
        idx = await ask_int("شمارهٔ گروه (۰ = بازگشت):", 1, len(groups))
        if idx is None:
            return
        g = groups[idx - 1]
        if not g.can_send:
            return t.err("شما اجازهٔ ارسال پیام در این گروه را ندارید؛ نمی‌توان آن را انتخاب کرد.")
        self.config.set_group(g.title, g.guid, g.can_send)
        t.ok(f"گروه «{g.title}» انتخاب شد.")

    # ---------- 2: schedule ----------
    async def schedule_new(self):
        group = self.need_group()
        if not group:
            return
        try:
            await verify_group_access(self.client, group["guid"])
        except ShadError as exc:
            return t.err(str(exc))

        say(f"گروه: {group['title']}", "cyan")
        say("متن پیام را بنویسید. برای پایان، یک خط خالی بفرستید (۰ در خط اول = لغو).")
        lines = []
        while True:
            line = await aask(">")
            if not lines and line.strip() == "0":
                return
            if line == "":
                if lines:
                    break
                continue
            lines.append(line)
        text = "\n".join(lines)  # sent to Shad exactly as typed

        when = None
        while when is None:
            date_s = await aask("تاریخ شمسی (YYYY/MM/DD) [۰ = لغو]:")
            if date_s.strip() == "0":
                return
            time_s = await aask("ساعت (HH:MM) به وقت تهران [۰ = لغو]:")
            if time_s.strip() == "0":
                return
            try:
                when = build_schedule_datetime(date_s, time_s)
            except ValueError as exc:
                t.err(str(exc))

        t.rule()
        say("پیش‌نمایش:", "bold")
        say(f"گروه  : {group['title']}")
        say(f"زمان  : {format_long(when)}  ({format_datetime(when)} - Asia/Tehran)")
        say("متن   :")
        say(text)
        t.rule()

        allow_dup = False
        if is_duplicate(self.config, group["guid"], text, when):
            t.warn("همین پیام برای همین زمان قبلاً زمان‌بندی شده است.")
            if not await confirm("باز هم ثبت شود؟"):
                return
            allow_dup = True
        if not await confirm("پیام زمان‌بندی شود؟"):
            return t.info("لغو شد.")

        t.info("در حال ارسال درخواست به شاد...")
        try:
            res = await schedule_message(self.client, self.config, group["guid"],
                                         text, when, allow_duplicate=allow_dup)
        except DuplicateError as exc:
            return t.warn(str(exc))
        except ShadError as exc:
            return t.err(str(exc))
        t.ok("سرور شاد درخواست را پذیرفت." + (" (در فهرست تأیید شد)" if res.verified_in_list else ""))
        if res.message_id:
            say(f"شناسه: {res.message_id}")
        if res.note:
            t.warn(res.note)
        t.info("ارسال در زمان مقرر توسط سرور شاد انجام می‌شود؛ نیازی به روشن ماندن ربات نیست.")

    # ---------- listing helpers ----------
    async def load_scheduled(self, group) -> list[ScheduledMessage]:
        try:
            return await fetch_scheduled(self.client, group["guid"])
        except ShadError as exc:
            t.err(str(exc))
            return []

    @staticmethod
    def print_scheduled(msgs: list[ScheduledMessage]):
        for i, m in enumerate(msgs, 1):
            when = format_datetime(m.when) if m.when else "نامشخص"
            preview = m.text.replace("\n", " ")
            preview = preview if len(preview) <= 60 else preview[:57] + "..."
            date = format_date(m.when) if m.when else "نامشخص"
            hour = m.when.strftime("%H:%M") if m.when else "نامشخص"
            t.rule()
            say(f"[{i}] تاریخ: {date}   ساعت: {hour}", "cyan")
            say(f"متن  : {preview}")
            say(f"شناسه: {m.message_id}")
            say(f"وضعیت: {m.status}")
        t.rule()

    # ---------- 3: view ----------
    async def view_scheduled(self):
        group = self.need_group()
        if not group:
            return
        msgs = await self.load_scheduled(group)
        if not msgs:
            return t.info("هیچ پیام زمان‌بندی‌شده‌ای وجود ندارد.")
        say(f"گروه: {group['title']}  |  تعداد: {len(msgs)}", "bold")
        self.print_scheduled(msgs)

    async def pick_scheduled(self, group):
        msgs = await self.load_scheduled(group)
        if not msgs:
            t.info("هیچ پیام زمان‌بندی‌شده‌ای وجود ندارد.")
            return None
        self.print_scheduled(msgs)
        idx = await ask_int("شمارهٔ پیام (۰ = بازگشت):", 1, len(msgs))
        return None if idx is None else msgs[idx - 1]

    # ---------- 4: cancel ----------
    async def cancel(self):
        group = self.need_group()
        if not group:
            return
        msg = await self.pick_scheduled(group)
        if not msg:
            return
        say("پیام انتخاب‌شده: " + msg.text[:80].replace("\n", " "))
        if not await confirm("این پیام لغو (حذف) شود؟ این کار قابل بازگشت نیست."):
            return t.info("لغو نشد.")
        try:
            await cancel_scheduled(self.client, group["guid"], msg.message_id)
        except ShadError as exc:
            return t.err(str(exc))
        remaining = await self.load_scheduled(group)  # refresh
        if any(m.message_id == msg.message_id for m in remaining):
            t.warn("درخواست پذیرفته شد اما پیام هنوز در فهرست است. دوباره بررسی کنید.")
        else:
            t.ok("پیام لغو شد.")

    # ---------- 5: send now ----------
    async def send_immediately(self):
        group = self.need_group()
        if not group:
            return
        msg = await self.pick_scheduled(group)
        if not msg:
            return
        say("پیام انتخاب‌شده: " + msg.text[:80].replace("\n", " "))
        if not await confirm(f"همین حالا در گروه «{group['title']}» ارسال شود؟"):
            return t.info("ارسال نشد.")
        try:
            await send_now(self.client, group["guid"], msg.message_id)
        except ShadError as exc:
            return t.err(str(exc))
        remaining = await self.load_scheduled(group)  # refresh
        if any(m.message_id == msg.message_id for m in remaining):
            t.warn("درخواست پذیرفته شد اما پیام هنوز در فهرست زمان‌بندی است. دوباره بررسی کنید.")
        else:
            t.ok("پیام ارسال شد و از فهرست زمان‌بندی خارج شد.")

    # ---------- 6: show group ----------
    async def show_group(self):
        g = self.config.selected_group
        if not g:
            return t.warn("هنوز گروهی انتخاب نشده است.")
        say(f"گروه انتخاب‌شده: {g['title']}", "green")
        say(f"دسترسی ارسال هنگام انتخاب: {'بله' if g.get('can_send') else 'خیر'}")

    # ---------- 7: settings ----------
    async def settings(self):
        while True:
            shaping = self.config.get_setting("persian_shaping", True)
            colors = self.config.get_setting("colors", True)
            t.rule()
            say(f"1. اصلاح نمایش فارسی در ترمینال: {'روشن' if shaping else 'خاموش'}")
            say(f"2. رنگ‌ها: {'روشن' if colors else 'خاموش'}")
            say("3. پاک‌کردن گروه انتخاب‌شده")
            say("4. پاک‌کردن تاریخچهٔ محلی پیام‌های ثبت‌شده")
            say("5. وضعیت وابستگی‌های نمایش فارسی")
            say("0. بازگشت")
            choice = await ask_int("گزینه:", 1, 5)
            if choice is None:
                return
            if choice == 1:
                self.config.set_setting("persian_shaping", not shaping)
                persian.set_enabled(not shaping)
            elif choice == 2:
                self.config.set_setting("colors", not colors)
                t.set_colors(not colors)
            elif choice == 3:
                self.config.clear_group()
                t.ok("گروه انتخاب‌شده پاک شد.")
            elif choice == 4:
                if await confirm("تاریخچهٔ محلی پاک شود؟ (پیام‌های روی سرور شاد حذف نمی‌شوند)"):
                    self.config.clear_history()
                    t.ok("پاک شد.")
            elif choice == 5:
                say("arabic-reshaper / python-bidi: " + ("نصب‌شده" if persian.AVAILABLE else "نصب نیست"))
                say("توجه: این کتابخانه‌ها فقط نمایش خروجی را اصلاح می‌کنند، نه ورودی ترمینال.")

    # ---------- main loop ----------
    async def run(self):
        actions = {1: self.select_group, 2: self.schedule_new, 3: self.view_scheduled,
                   4: self.cancel, 5: self.send_immediately, 6: self.show_group, 7: self.settings}
        while True:
            print()
            t.banner()
            g = self.config.selected_group
            say("گروه فعلی: " + (g["title"] if g else "—"), "dim")
            say(f"اکنون (تهران): {format_datetime(now_tehran())}", "dim")
            for line in MENU:
                say(line)
            choice = await ask_int("گزینه را انتخاب کنید:", 1, 8, allow_cancel=False)
            if choice == 8:
                return
            try:
                await actions[choice]()
            except (ShadError, UserAbort):
                raise
            except Exception as exc:  # keep the app usable after unexpected errors
                t.err(f"خطای غیرمنتظره: {type(exc).__name__}: {str(exc)[:150]}")


async def main() -> int:
    config = Config().load()
    persian.set_enabled(config.get_setting("persian_shaping", True))
    t.set_colors(config.get_setting("colors", True))
    t.banner()
    if config.load_warning:
        t.warn(config.load_warning)
    if not persian.AVAILABLE:
        t.warn("Persian display libraries not installed; Persian text may look reversed.")

    conn = ShadConnection()
    try:
        while True:
            t.info("در حال اتصال به شاد (در اولین اجرا، مراحل ورود را دنبال کنید)...")
            try:
                await conn.connect()
                break
            except ShadError as exc:
                t.err(str(exc))
                if not await confirm("دوباره تلاش شود؟"):
                    return 1
        t.ok("اتصال برقرار شد.")
        await App(config, conn).run()
    except UserAbort:
        pass
    finally:
        await conn.close()
        t.info("خداحافظ!")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print()
        sys.exit(130)
