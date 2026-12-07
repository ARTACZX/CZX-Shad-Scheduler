"""Scheduler/message tests with a MOCKED Shad client. No real messages are ever sent."""
import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from core.client import ShadError
from core.groups import parse_groups
from core.messages import cancel_scheduled, parse_scheduled
from core.scheduler import DuplicateError, schedule_message
from utils.config import Config
from utils.jalali import TEHRAN


def run(coro):
    return asyncio.run(coro)


class FakeClient:
    def __init__(self, send_resp=None, listing=None, send_exc=None):
        self.send_resp = send_resp
        self.listing = listing or {"status": "OK", "messages": []}
        self.send_exc = send_exc
        self.send_calls = []

    async def send_message(self, **kw):
        self.send_calls.append(kw)
        if self.send_exc:
            raise self.send_exc
        return self.send_resp

    async def get_scheduled_messages(self, chat):
        return self.listing

    async def delete_message(self, **kw):
        return {"status": "OK"}


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(Path(self.tmp.name) / "c.json")
        self.when = datetime.now(TEHRAN) + timedelta(days=1)

    def tearDown(self):
        self.tmp.cleanup()

    def test_success_sends_text_unmodified_and_verifies(self):
        text = "سلام\nدوستان"
        listing = {"status": "OK", "messages": [
            {"message_id": "77", "text": text, "time": int(self.when.timestamp())}]}
        client = FakeClient({"status": "OK", "message_update": {"message_id": "77"}}, listing)
        res = run(schedule_message(client, self.cfg, "g1", text, self.when))
        self.assertEqual(res.message_id, "77")
        self.assertTrue(res.verified_in_list)
        self.assertEqual(client.send_calls[0]["text"], text)
        self.assertEqual(client.send_calls[0]["schedule_time"], self.when)

    def test_server_rejection_is_not_success(self):
        client = FakeClient({"status": "ERROR", "status_det": "NOPE"})
        with self.assertRaises(ShadError):
            run(schedule_message(client, self.cfg, "g1", "hi", self.when))
        self.assertEqual(self.cfg.history, [])

    def test_empty_or_none_response_is_not_success(self):
        for resp in (None, {}, "ok"):
            with self.assertRaises(ShadError):
                run(schedule_message(FakeClient(resp), self.cfg, "g1", "hi", self.when))

    def test_network_error_wrapped(self):
        client = FakeClient(send_exc=ConnectionError("down"))
        with self.assertRaises(ShadError):
            run(schedule_message(client, self.cfg, "g1", "hi", self.when))

    def test_duplicate_blocked(self):
        client = FakeClient({"status": "OK"})
        run(schedule_message(client, self.cfg, "g1", "hi", self.when))
        with self.assertRaises(DuplicateError):
            run(schedule_message(client, self.cfg, "g1", "hi", self.when))
        self.assertEqual(len(client.send_calls), 1)

    def test_empty_text_and_naive_time_rejected(self):
        client = FakeClient({"status": "OK"})
        with self.assertRaises(ShadError):
            run(schedule_message(client, self.cfg, "g1", "   ", self.when))
        with self.assertRaises(ShadError):
            run(schedule_message(client, self.cfg, "g1", "x", datetime.now() + timedelta(days=1)))
        self.assertEqual(client.send_calls, [])


class ParsingTests(unittest.TestCase):
    def test_parse_scheduled_empty_and_malformed(self):
        self.assertEqual(parse_scheduled({"status": "OK"}), [])
        self.assertEqual(parse_scheduled({"status": "OK", "messages": []}), [])
        with self.assertRaises(ShadError):
            parse_scheduled(None)
        with self.assertRaises(ShadError):
            parse_scheduled({"messages": "bad"})
        self.assertEqual(parse_scheduled({"messages": [None, {"no_id": 1}]}), [])

    def test_parse_scheduled_sorted(self):
        res = parse_scheduled({"messages": [
            {"message_id": "2", "text": "b", "time": 2000000000},
            {"message_id": "1", "text": "a", "time": 1900000000}]})
        self.assertEqual([m.message_id for m in res], ["1", "2"])

    def test_cancel_uses_scheduled_type(self):
        client = FakeClient()
        client.delete_message = mock.AsyncMock(return_value={"status": "OK"})
        run(cancel_scheduled(client, "g", "5"))
        client.delete_message.assert_awaited_once_with(chat="g", message_id="5", type="Scheduled")

    def test_parse_groups_filters(self):
        chats = [
            {"object_guid": "g1", "abs_object": {"type": "Group", "title": "B"}, "access": ["SendMessages"]},
            {"object_guid": "g2", "abs_object": {"type": "Group", "title": "A"}, "access": []},
            {"object_guid": "u1", "abs_object": {"type": "User", "title": "U"}},
            {"abs_object": {"type": "Group", "title": "no guid"}},
            "junk",
        ]
        groups = parse_groups({"chats": chats})
        self.assertEqual([(g.title, g.can_send) for g in groups], [("A", False), ("B", True)])
        with self.assertRaises(ShadError):
            parse_groups(42)


if __name__ == "__main__":
    unittest.main()
