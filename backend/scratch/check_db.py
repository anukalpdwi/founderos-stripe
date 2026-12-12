import sqlite3
import json

conn = sqlite3.connect("backend/app/db/founderos.db")
conn.row_factory = sqlite3.Row
r = conn.execute("SELECT * FROM persistent_tasks ORDER BY created_at DESC LIMIT 5").fetchall()
for row in r:
    print("TASK:", row["id"], row["status"], row["goal"])
    if "3850d7b9c1d6" in row["id"]:
        print("DELIVERABLE:", row["deliverable"])
        events = conn.execute("SELECT * FROM persistent_task_events WHERE task_id = ?", (row["id"],)).fetchall()
        for ev in events:
            print("EVENT:", ev["event_type"], ev["payload"])
        txns = conn.execute("SELECT * FROM atxp_transactions WHERE correlation_id = ?", (row["id"],)).fetchall()
        for tx in txns:
            print("TXN:", dict(tx))
