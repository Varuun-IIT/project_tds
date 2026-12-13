"""Offline tests: the model and Telegram are faked, so nothing is sent or billed."""

import asyncio
import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import pick_missed
from sandbox import Sandbox
from solver import Solver


def use(name, **args):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=f"id-{name}", name=name, input=args)])


def review(approved, problems=""):
    text = json.dumps({"approved": approved, "problems": problems})
    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])


class FakeClient:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = NS(messages=NS(create=self.create))

    async def create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=lambda o: vars(o))))
        return self.responses.pop(0)


class FakeIO:
    def __init__(self):
        self.sent = []

    async def send(self, chat, text, path=None):
        self.sent.append((chat, text))
        return "sent"

    async def read_chat(self, chat, limit):
        return "history"


def solve(*responses):
    client, io = FakeClient(*responses), FakeIO()
    outcome = asyncio.run(Solver(client, Sandbox(local=True), io).solve("task"))
    return outcome, io, client


class SolverTests(unittest.TestCase):
    def test_runs_code_then_sends_reviewed_answer(self):
        outcome, io, client = solve(
            use("run_code", language="python", code="print(6*7)"),
            use("submit_answer", chat="bot", text="42"),
            review(True),
        )
        self.assertEqual((outcome.status, io.sent), ("sent", [("bot", "42")]))
        self.assertIn("42", client.requests[1]["messages"][-1]["content"][0]["content"])

    def test_rejected_answer_is_retried(self):
        outcome, io, client = solve(
            use("submit_answer", chat="bot", text="41"),
            review(False, "off by one"),
            use("submit_answer", chat="bot", text="42"),
            review(True),
        )
        self.assertEqual(io.sent, [("bot", "42")])
        self.assertIn("off by one", client.requests[2]["messages"][-1]["content"][0]["content"])

    def test_sends_after_two_rejections(self):
        answer = use("submit_answer", chat="bot", text="x")
        outcome, io, _ = solve(answer, review(False, "a"), answer, review(False, "b"), answer)
        self.assertEqual((outcome.status, io.sent), ("sent", [("bot", "x")]))

    def test_ignore_sends_nothing(self):
        outcome, io, _ = solve(use("ignore_message", reason="just a score"))
        self.assertEqual((outcome.status, io.sent), ("ignored", []))

    def test_attachment_cannot_escape_workspace(self):
        outcome, io, _ = solve(
            use("submit_answer", chat="bot", text="x", file="../../secrets"),
            use("ignore_message", reason="give up"),
        )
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
