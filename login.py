"""Run once on your own computer to create TG_SESSION. Never share or commit its output."""

import os

from telethon.sessions import StringSession
from telethon.sync import TelegramClient

api_id = int(os.environ.get("TG_API_ID") or input("api_id (from https://my.telegram.org): "))
api_hash = os.environ.get("TG_API_HASH") or input("api_hash: ").strip()

with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("\nYour groups (use the id or exact title as TG_GROUP):")
    for dialog in client.iter_dialogs():
        if dialog.is_group:
            print(f"  {dialog.id}  {dialog.name}")
    print("\nTG_SESSION (anyone with this string can use your Telegram account):\n")
    print(client.session.save())
