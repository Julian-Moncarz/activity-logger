#!/usr/bin/env python3
"""Save the Claude app's session-switch history before its logs rotate away.

The Claude desktop app logs every session switch in ~/Library/Logs/Claude/main*.log as
"LocalSessions.setFocusedSession: sessionId=<id>". The id is "local_<uuid>" for a local
session, "session_<id>" for a cloud one, or "null" when no session is open (the new-session
screen, or another view). A switch between two sessions also logs a "null" in the same
second, usually just before the new id. That null is dropped. A null with no other id in its
second is kept as session null, since it marks a real stretch with no session open.

It also logs "Mapping internal session local_<id> to CLI session <uuid>", which ties a session
to its transcript in ~/.claude/projects/*/<uuid>.jsonl.

The app keeps about five 10 MB logs, roughly two weeks. This script writes both kinds of line
to ~/personal-tools/data/activity-logger/claude-focus.jsonl. Lines still in the app's logs
are rebuilt from them on every run, and older saved lines are kept, so the history outlives
the rotation. Safe to run any number of times.

Times are the app's naive local times, as logged. "seq" orders lines within one second, so a
quick A to B to A switch keeps both As. "tz" is this Mac's UTC offset when the line was first
saved. The Mac has been on Pacific time since before these logs begin (2026-11-25).

Since logger 1.1 (2026-12-13) the activity log itself records the open session for Claude
segments, so this file matters most for 2026-11-25 to 2026-12-13.
"""
import glob
import json
import os
import re
import time

LOGS = os.path.expanduser("~/Library/Logs/Claude/main*.log")
OUT = os.path.expanduser("~/personal-tools/data/activity-logger/claude-focus.jsonl")

STAMP = r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)"
FOCUS = re.compile(STAMP + r" .*setFocusedSession: sessionId=(\S+)")
MAP = re.compile(STAMP + r" .*Mapping internal session (local_[0-9a-f-]+) to CLI session ([0-9a-f-]+)")


def utc_offset():
    secs = -(time.altzone if time.localtime().tm_isdst > 0 else time.timezone)
    sign = "+" if secs >= 0 else "-"
    secs = abs(secs)
    return f"{sign}{secs // 3600:02d}:{secs % 3600 // 60:02d}"


def parse_logs():
    """All focus and map lines from the app's logs, in log order."""
    lines = []
    # Oldest file first, so lines keep their order.
    for path in sorted(glob.glob(LOGS), key=os.path.getmtime):
        with open(path, errors="ignore") as f:
            for line in f:
                m = FOCUS.match(line)
                if m:
                    sid = m[2].rstrip(",;")
                    lines.append({"type": "focus", "time": m[1], "session": None if sid == "null" else sid})
                    continue
                m = MAP.match(line)
                if m:
                    lines.append({"type": "map", "time": m[1], "session": m[2], "cli_session": m[3]})
    # Drop a focus null when a real id is logged in the same second.
    real_secs = {r["time"] for r in lines if r["type"] == "focus" and r["session"]}
    lines = [r for r in lines
             if not (r["type"] == "focus" and r["session"] is None and r["time"] in real_secs)]
    # Number lines within each second, keeping log order.
    seq = {}
    for r in lines:
        r["seq"] = seq.get(r["time"], 0)
        seq[r["time"]] = r["seq"] + 1
    return lines


def main():
    old = []
    if os.path.exists(OUT):
        with open(OUT) as f:
            old = [json.loads(l) for l in f if l.strip()]
    fresh = parse_logs()
    if not fresh:
        print("No Claude log lines found; left the file as it is.")
        return
    start = min(r["time"] for r in fresh)
    # Keep each saved line's first-seen offset.
    tz_of = {(r["type"], r["time"], r.get("session"), r.get("seq", 0)): r.get("tz") for r in old}
    now_tz = utc_offset()
    for r in fresh:
        r["tz"] = tz_of.get((r["type"], r["time"], r.get("session"), r["seq"])) or now_tz
    kept = [r for r in old if r["time"] < start]
    out = kept + fresh
    out.sort(key=lambda r: (r["time"], r["seq"]))
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        for r in out:
            f.write(json.dumps(r, sort_keys=True) + "\n")
    os.replace(tmp, OUT)
    print(f"{len(out)} lines in {OUT} ({len(kept)} older than the app's logs, {len(fresh)} from them)")


if __name__ == "__main__":
    main()
