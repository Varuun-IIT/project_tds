"""Listens to Telegram as the user and hands incoming messages to the solver.

The GitHub Actions log of a public repository is public, so nothing logged here
may contain message text, names or ids of people. Details go to Saved Messages.
"""

import asyncio
import datetime as dt
import logging
import os
import time
from collections import deque

from sandbox import Sandbox
from solver import Solver

log = logging.getLogger("agent")

BOT = os.environ.get("TDS_BOT") or "tdsiitmbot"
RUN_SECONDS = int(os.environ.get("RUN_SECONDS") or 340 * 60)
CATCHUP_MINUTES = 30
MAX_SENDS_PER_HOUR = 30


def pick_missed(messages, now, minutes=CATCHUP_MINUTES):
    """Newest recent bot message that we have not replied to. `messages` is newest first."""
    for message in messages:
        if message.out:
            return None
        if now - message.date <= dt.timedelta(minutes=minutes):
            return message
    return None


class TelegramIO:
    def __init__(self, client, bot, group, workdir):
        self.client, self.bot, self.group, self.workdir = client, bot, group, workdir
        self.sent = deque()

    def _peer(self, chat):
        if chat == "bot":
            return self.bot
        if self.group is None:
            raise ValueError("no project group is configured")
        return self.group

    async def describe(self, message) -> str:
        sender = await message.get_sender()
        who = "me" if message.out else (getattr(sender, "username", None)
                                        or getattr(sender, "first_name", None) or "unknown")
        line = f"[id {message.id} | {message.date:%H:%M:%S} UTC | {who}] {message.raw_text}"
        if message.file and (message.file.size or 0) <= 20_000_000:
            name = f"{message.id}_{os.path.basename(message.file.name or 'file' + (message.file.ext or ''))}"
            target = self.workdir / name
            if not target.exists():
                await message.download_media(file=str(target))
            line += f" [attachment saved at /work/{name}]"
        if message.buttons:
            line += " [buttons: " + ", ".join(b.text for row in message.buttons for b in row) + "]"
        return line

    async def read_chat(self, chat, limit) -> str:
        messages = await self.client.get_messages(self._peer(chat), limit=limit)
        return "\n".join([await self.describe(m) for m in reversed(messages)])

    async def send(self, chat, text, path=None) -> str:
        now = time.monotonic()
        while self.sent and now - self.sent[0] > 3600:
            self.sent.popleft()
        if len(self.sent) >= MAX_SENDS_PER_HOUR:
            raise RuntimeError("hourly send limit reached")
        peer = self._peer(chat)
        if path:
            await self.client.send_file(peer, str(path), caption=text)
        else:
            await self.client.send_message(peer, text, parse_mode=None, link_preview=False)
        self.sent.append(now)
        return "sent"

    async def click(self, message_id, button_text) -> str:
        message = await self.client.get_messages(self.bot, ids=message_id)
        if message is None or not message.buttons:
            raise ValueError("that message has no buttons")
        result = await message.click(text=button_text)
        return f"clicked; response: {getattr(result, 'message', None) or 'none'}"

    async def report(self, text):
        try:
            await self.client.send_message("me", text[:4000], parse_mode=None, link_preview=False)
        except Exception as exc:  # a lost report must not stop the agent
            log.error("report failed: %s", type(exc).__name__)


async def find_group(client, wanted):
    """`wanted` is a numeric chat id, an @username or the exact group title."""
    if not wanted:
        return None
    async for dialog in client.iter_dialogs():
        entity = dialog.entity
        if wanted in (str(dialog.id), dialog.name) or wanted.lstrip("@") == getattr(entity, "username", None):
            return entity
    raise SystemExit("TG_GROUP does not match any chat in this account")


async def handle(io, solver, chat, message):
    started = time.monotonic()
    log.info("handling a %s message", chat)
    try:
        history = await io.read_chat(chat, 15)
        other = ""
        if io.group is not None:
            other_chat = "group" if chat == "bot" else "bot"
            other = f"\n\nRecent messages in the {other_chat} chat:\n{await io.read_chat(other_chat, 10)}"
        task = (
            f"Current time: {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M:%S} UTC\n"
            f"Trigger message, in the {chat} chat:\n{await io.describe(message)}\n\n"
            f"Recent messages in that chat:\n{history}{other}"
        )
        outcome = await solver.solve(task)
    except Exception as exc:
        log.error("handling failed: %s", type(exc).__name__)
        await io.report(f"Agent error on a {chat} message: {type(exc).__name__}: {exc}\n\n{message.raw_text}")
        return
    seconds = time.monotonic() - started
    log.info("outcome %s after %.0fs", outcome.status, seconds)
    if outcome.status != "ignored":
        problems = "\n".join(f"- {r['problems']}" for r in outcome.reviews if not r["approved"])
        await io.report(
            f"Agent {outcome.status} ({seconds:.0f}s)\n\nMessage:\n{message.raw_text[:1500]}\n\n"
            f"Answer/reason:\n{outcome.detail[:1500]}"
            + (f"\n\nReview rejections:\n{problems}" if problems else "")
        )


async def main():
    import anthropic
    from telethon import TelegramClient, events
    from telethon.sessions import StringSession

    client = TelegramClient(
        StringSession(os.environ["TG_SESSION"]),
        int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"],
    )
    await client.connect()
    if not await client.is_user_authorized():
        raise SystemExit("TG_SESSION is no longer valid; run login.py again")

    sandbox = Sandbox()
    sandbox.start()
    bot = await client.get_entity(BOT)
    group = await find_group(client, os.environ.get("TG_GROUP", "").strip())
    io = TelegramIO(client, bot, group, sandbox.workdir)
    solver = Solver(anthropic.AsyncAnthropic(timeout=180), sandbox, io)
    queue: asyncio.Queue = asyncio.Queue()

    @client.on(events.NewMessage(chats=bot, incoming=True))
    async def from_bot(event):
        queue.put_nowait(("bot", event.message))

    if group is not None:
        @client.on(events.NewMessage(chats=group, incoming=True))
        async def from_group(event):
            # Only the course bot, mentions of the user and replies to the user wake the agent.
            if event.sender_id == bot.id or event.message.mentioned:
                queue.put_nowait(("group", event.message))

    missed = pick_missed(await client.get_messages(bot, limit=20), dt.datetime.now(dt.timezone.utc))
    if missed:
        queue.put_nowait(("bot", missed))

    log.info("listening (group %s)", "configured" if group is not None else "not configured")
    end = time.monotonic() + RUN_SECONDS
    seen = set()
    while (left := end - time.monotonic()) > 0:
        try:
            chat, message = await asyncio.wait_for(queue.get(), timeout=min(left, 60))
        except asyncio.TimeoutError:
            if not client.is_connected():
                raise SystemExit("lost the Telegram connection")
            continue
        if (chat, message.id) in seen:
            continue
        seen.add((chat, message.id))
        await handle(io, solver, chat, message)

    log.info("run time over; handing over to the next run")
    await client.disconnect()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s")
    log.setLevel(logging.INFO)
    logging.getLogger("solver").setLevel(logging.INFO)
    asyncio.run(main())
