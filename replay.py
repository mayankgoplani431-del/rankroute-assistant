"""Runs all four weeks of the data pack through the assistant and reports what it did.

Run:  python replay.py

Students in the files never chat back, so this shows speed and safety. It cannot show extra admissions.
"""
from datetime import datetime, timedelta
from statistics import median

from desk import HERE, MAX_STARTED, Desk, when
from rules import is_open, is_quiet

END = datetime(2026, 12, 5, 19)


def replay():
    desk = Desk()
    desk.connect(HERE / "data")
    desk.advance(END)
    return desk


def replay_with_our_list():
    """The same calls at the same times by the same counsellors, but each goes to the first student on our list."""
    desk = Desk()
    desk.connect(HERE / "data")
    calls = [(at, row) for at, kind, row in desk.coming if kind == "call"]
    desk.coming = [item for item in desk.coming if item[1] == "enquiry"]
    for at, call in calls:
        desk.advance(at)
        centre = desk.one("SELECT centre FROM counsellors WHERE name = ?", call["counsellor"])["centre"]
        students = [s for s in desk.list_for(centre) if not desk.why_not_call(s)]
        own = [s for s in students if s["owner"] == call["counsellor"]]
        if students:
            desk._record_call((own or students)[0]["id"], call["counsellor"], call["result"])
    desk.advance(END)
    return desk


def first_calls(desk):
    """How soon students got a first call, and who was never called although we may call them."""
    students = desk.all("SELECT s.centre, s.contact, min(e.created_at) AS enquired_at,"
                        " (SELECT min(called_at) FROM calls WHERE student_id = s.id) AS called_at"
                        " FROM students s JOIN enquiries e ON e.student_id = s.id GROUP BY s.id")
    in_hours = [s for s in students if is_open(when(s["enquired_at"]))]
    soon = [s for s in students if s["called_at"] and when(s["called_at"]) - when(s["enquired_at"]) < timedelta(hours=1)]
    soon_in_hours = [s for s in soon if is_open(when(s["enquired_at"]))]
    never = [s["centre"] for s in students if not s["called_at"] and s["contact"] == "call"]
    return {
        "calls made": desk.one("SELECT count(*) FROM calls")[0],
        "called within an hour": f"{len(soon) / len(students):.0%}",
        "called within an hour, if they enquired in working hours": f"{len(soon_in_hours) / len(in_hours):.0%}",
        "never called, without those who said do not call": len(never),
        "of these, at Riverside": never.count("Riverside"),
    }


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
    real = replay()
    for name, value in results(real).items():
        print(f"{name:<48} {value}")
    print("\nThe same calls, as they were made and in the order of our list")
    ours = first_calls(replay_with_our_list())
    for name, value in first_calls(real).items():
        print(f"{name:<58} {value:<8} {ours[name]}")
