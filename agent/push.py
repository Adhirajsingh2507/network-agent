"""Expo push notifications (delivered to Android via FCM). Never raises: a failed push must not break a run."""
import os

import httpx

from agent import db

URL = "https://exp.host/--/api/v2/push/send"


def send(con, title: str, body: str, data: dict | None = None) -> None:
    tokens = [r["token"] for r in con.execute("SELECT token FROM devices")]
    if not tokens:
        return
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if tok := os.environ.get("EXPO_ACCESS_TOKEN"):
        headers["Authorization"] = f"Bearer {tok}"
    msgs = [{"to": t, "title": title, "body": body[:400], "data": data or {}, "sound": "default",
             "channelId": "default", "priority": "high"} for t in tokens]
    try:
        r = httpx.post(URL, json=msgs, headers=headers, timeout=15)
        for t, ticket in zip(tokens, r.json().get("data", [])):
            if ticket.get("details", {}).get("error") == "DeviceNotRegistered":
                con.execute("DELETE FROM devices WHERE token=?", (t,))
    except Exception as e:  # noqa: BLE001
        print(f"push failed: {e}")


def notify(con, run_id: str | None, task: str, msg: str, level: str = "info", data: dict | None = None) -> None:
    """Event row (app feed) + push (phone). Used for every task update and the summary."""
    eid = db.event(con, run_id, task, msg, level)
    print(f"[{task}] {msg}", flush=True)
    icon = {"warn": "⚠️ ", "error": "❌ "}.get(level, "")
    send(con, f"{icon}network-agent · {task.replace('_', ' ')}", msg, {"event_id": eid, **(data or {})})
