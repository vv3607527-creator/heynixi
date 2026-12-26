"""Inspect the Windows toast-notification database (schema + payloads).

Copies wpndatabase.db (+ -wal / -shm) to a temp dir, then prints the schema,
recent rows, their handler app ids and the toast XML payload. Payloads may
come back as str or bytes depending on the column affinity, so both shapes
are handled.
"""
from __future__ import annotations

import pathlib
import shutil
import sqlite3
import tempfile

import xml.etree.ElementTree as ET

src = pathlib.Path.home() / "AppData/Local/Microsoft/Windows/Notifications/wpndatabase.db"
tmp = pathlib.Path(tempfile.gettempdir()) / "nixi-wpn-probe"
if tmp.exists():
    shutil.rmtree(tmp)
tmp.mkdir(parents=True, exist_ok=True)
for suffix in ("", "-wal", "-shm"):
    s = pathlib.Path(str(src) + suffix)
    if s.exists():
        shutil.copy2(s, tmp / ("wpndatabase.db" + suffix))

db = sqlite3.connect(str(tmp / "wpndatabase.db"))
db.row_factory = sqlite3.Row

tables = db.execute("select name from sqlite_master where type='table'").fetchall()
print("TABLES:", [r["name"] for r in tables])

ncols = [r["name"] for r in db.execute("pragma table_info(Notification)")]
print("NOTIFICATION COLS:", ncols)

hcols = [r["name"] for r in db.execute("pragma table_info(NotificationHandler)")]
print("NOTIFICATIONHANDLER COLS:", hcols)

count = db.execute("select count(*) from Notification").fetchone()[0]
print("TOTAL ROWS:", count)

handlers: dict[str, dict] = {}
for h in db.execute("select * from NotificationHandler"):
    handlers[h["RecordId"]] = dict(h)
print(
    "HANDLERS:",
    {k: (v.get("PrimaryId"), v.get("HandlerType")) for k, v in handlers.items()},
)

rows = db.execute(
    "select * from Notification order by ArrivalTime desc limit 8"
).fetchall()
for row in rows:
    d = dict(row)
    payload = d.get("Payload")
    text = payload if isinstance(payload, str) else (payload or b"").decode("utf-8", errors="replace")
    h = handlers.get(d.get("HandlerId"), {})
    print("=" * 70)
    print("ID:", d.get("Id"), "TYPE:", d.get("Type"), "ARRIVAL:", d.get("ArrivalTime"))
    print("APP:", h.get("PrimaryId"), h.get("AppName"), h.get("AppId"))
    print("PAYLOAD_LEN:", len(text))
    if text.strip():
        try:
            root = ET.fromstring(text)
            texts = [el.text or "" for el in root.iter("text")]
            print("TOAST TEXTS:", texts)
        except ET.ParseError as exc:
            print("XML parse err:", exc, "RAW:", text[:300])
db.close()
