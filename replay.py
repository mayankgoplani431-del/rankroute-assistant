"""Runs all four weeks of the data pack through the assistant and reports what it did.

Run:  python replay.py

Students in the files never chat back, so this shows speed and safety. It cannot show extra admissions.
"""
from datetime import datetime
from statistics import median

from desk import HERE, MAX_STARTED, Desk, when
from rules import is_quiet


def replay():
    desk = Desk()
    desk.connect(HERE / "data")
    desk.advance(datetime(2026, 12, 5, 19))
    return desk


def results(desk):
    count = lambda sql: desk.one(sql)[0]
    first_replies = desk.all(
        "SELECT min(e.created_at) AS enquired_at, m.sent_at FROM messages m JOIN enquiries e ON e.student_id = m.student_id"
        " WHERE m.kind = 'hello' AND m.sent_at IS NOT NULL GROUP BY m.student_id")
    waits = [(when(r["sent_at"]) - when(r["enquired_at"])).total_seconds() / 3600 for r in first_replies]
    started = desk.all("SELECT * FROM messages WHERE started = 1 AND sent_at IS NOT NULL")
    return {
        "enquiries": count("SELECT count(*) FROM enquiries"),
        "students": count("SELECT count(*) FROM students"),
        "rows not usable": count("SELECT count(*) FROM problems"),
        "students who got a first reply": len(waits),
        "answered at once": sum(wait == 0 for wait in waits),
        "typical wait, hours": median(waits),
        "longest wait, hours": round(max(waits), 1),
        "messages started": len(started),
        "started between 9 pm and 8 am": sum(is_quiet(when(m["sent_at"])) for m in started),
        f"most started to one student (limit {MAX_STARTED})": max(desk.started(s["id"]) for s in desk.all("SELECT id FROM students")),
        "marked write, do not call": count("SELECT count(*) FROM students WHERE contact = 'write'"),
        "moved from an absent counsellor": count("SELECT count(*) FROM students WHERE moved_from != ''"),
    }


if __name__ == "__main__":
    for name, value in results(replay()).items():
        print(f"{name:<48} {value}")
