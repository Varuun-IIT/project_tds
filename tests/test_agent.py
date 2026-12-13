"""Offline tests: Telegram and the reviewer are faked, so nothing is sent or used."""

import asyncio
import datetime as dt
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import pick_missed
from sandbox import Sandbox
from solver import Session


class FakeIO:
    def __init__(self):
        self.sent = []

    async def send(self, chat, text, path=None):
        self.sent.append((chat, text))
        return "sent"


def run(calls, verdicts=()):
    verdicts, io = list(verdicts), FakeIO()

    async def reviewer(prompt):
        return verdicts.pop(0)

    async def go():
        session = Session("task", Sandbox(local=True), io, reviewer)
        return session, [await session.call(name, args) for name, args in calls]

    session, results = asyncio.run(go())
    return session, io, results


def submit(text, **extra):
    return ("submit_answer", {"chat": "bot", "text": text, **extra})


def verdict(approved, problems=""):
    return {"approved": approved, "problems": problems}


class SessionTests(unittest.TestCase):
    def test_runs_code_then_sends_reviewed_answer(self):
        session, io, results = run(
            [("run_code", {"language": "python", "code": "print(6*7)"}), submit("42")], [verdict(True)])
        self.assertIn("42", results[0]["content"][0]["text"])
        self.assertEqual((session.status, io.sent), ("sent", [("bot", "42")]))

    def test_rejected_answer_is_retried(self):
        session, io, results = run(
            [submit("41"), submit("42")], [verdict(False, "off by one"), verdict(True)])
        self.assertIn("off by one", results[0]["content"][0]["text"])
        self.assertEqual(io.sent, [("bot", "42")])

    def test_sends_after_two_rejections(self):
        session, io, _ = run([submit("x")] * 3, [verdict(False, "a"), verdict(False, "b")])
        self.assertEqual(io.sent, [("bot", "x")])

    def test_sends_only_once(self):
        _, io, results = run([submit("a"), submit("b")], [verdict(True)])
        self.assertEqual(io.sent, [("bot", "a")])
        self.assertTrue(results[1]["is_error"])

    def test_ignore_sends_nothing(self):
        session, io, _ = run([("ignore_message", {"reason": "just a score"})])
        self.assertEqual((session.status, io.sent), ("ignored", []))

    def test_attachment_cannot_escape_workspace(self):
        _, io, results = run([submit("x", file="../../secrets")])
        self.assertTrue(results[0]["is_error"])
        self.assertEqual(io.sent, [])


class CatchUpTests(unittest.TestCase):
    now = dt.datetime(2026, 1, 1, 12, tzinfo=dt.timezone.utc)

    def message(self, out, minutes):
        return NS(out=out, date=self.now - dt.timedelta(minutes=minutes))

    def test_picks_unanswered_recent_message(self):
        newest = self.message(False, 2)
        self.assertIs(pick_missed([newest, self.message(True, 5)], self.now), newest)

    def test_skips_answered_and_old(self):
        self.assertIsNone(pick_missed([self.message(True, 1), self.message(False, 2)], self.now))
        self.assertIsNone(pick_missed([self.message(False, 90)], self.now))


if __name__ == "__main__":
    unittest.main()
