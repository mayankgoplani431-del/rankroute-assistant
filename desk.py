"""The front desk: students, messages, and the counsellors' list, kept in SQLite.

Three rules hold it together:
1. Every message RankRoute starts goes through _send_due(), so the limits are checked in one place.
2. Every student is on a counsellor's list from the moment they enquire.
3. What the assistant cannot answer goes to a counsellor, in the student's own words.

Nothing here can reach a real phone. A "sent" message is a row in a table.
"""
import csv
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from replies import fill, say
from rules import (CLOSED, Message, course_doubt, is_open, is_quiet, next_allowed, next_open,
                   read_message, student_key, working_days_between)

HERE = Path(__file__).parent
MAX_STARTED = 3                      # messages RankRoute may start to one student
REMIND_AFTER = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=2)     # after an unanswered call, or "I am busy"
AWAY_AFTER = 4                       # working days without a call, while colleagues are calling
CENTRE_HEAD = "Centre head"          # gets the students when a whole centre is away
JOINED = "Joined RankRoute"

# Why a call has to wait, shown to the counsellor
CHOSE = "The student chose a later time"
BUSY = "The student is busy now"
ASKED = "We asked the student for a time between 10 am and 7 pm"
ASK_FIRST = "The student does not want some calls. Read the last message and write first"
WROTE = "We wrote to the student about calls. Wait a day for the answer"

# RankRoute says a form is the student's own message. So these two are answers: they are not among the
# three. At night we may answer only a student who has just written.
ANSWERS_TO_A_FORM = ("hello", "hello_again")
JUST_WROTE = timedelta(hours=1)

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY, phone TEXT, first_name TEXT, name TEXT, centre TEXT, course TEXT,
    enquired_at TEXT, owner TEXT, moved_from TEXT DEFAULT '',
    status TEXT DEFAULT 'open', closed_why TEXT DEFAULT '',
    stopped INTEGER DEFAULT 0,        -- asked us not to write
    urgent INTEGER DEFAULT 0,         -- may be in danger
    contact TEXT DEFAULT 'call',      -- 'call' or 'write'
    speak_to TEXT DEFAULT '', class TEXT DEFAULT '',
    call_at TEXT,
    hold TEXT DEFAULT '',             -- why nobody may call before call_at, one of the five above
    call_after TEXT DEFAULT '',       -- the time of day they chose, such as 18:00
    questions TEXT DEFAULT '',        -- what a counsellor has to answer
    waiting INTEGER DEFAULT 0,        -- wrote in the chat and needs a counsellor
    asked TEXT DEFAULT '', hindi INTEGER DEFAULT 0,
    UNIQUE (phone, first_name));
CREATE TABLE IF NOT EXISTS enquiries (
    id TEXT PRIMARY KEY, student_id INTEGER, centre TEXT, course TEXT, source TEXT, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, student_id INTEGER, who TEXT, kind TEXT, text TEXT DEFAULT '',
    started INTEGER DEFAULT 0,        -- 1 if RankRoute started it, 0 for a direct answer
    due TEXT, sent_at TEXT);
CREATE TABLE IF NOT EXISTS calls (student_id INTEGER, counsellor TEXT, called_at TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS counsellors (
    name TEXT PRIMARY KEY, centre TEXT, last_active TEXT, marked_away INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS problems (row TEXT PRIMARY KEY, why TEXT);
CREATE TABLE IF NOT EXISTS clock (now TEXT);
CREATE INDEX IF NOT EXISTS by_due ON messages (sent_at, due);
CREATE INDEX IF NOT EXISTS by_student ON messages (student_id);
CREATE INDEX IF NOT EXISTS calls_by_student ON calls (student_id);
"""


def stamp(t):
    return t.isoformat(sep=" ", timespec="seconds")


def when(text):
    return datetime.fromisoformat(text).replace(tzinfo=None)


def class_name(value):
    return "Class 12 passed" if value == "12 passed" else f"Class {value}"


class Desk:
    def __init__(self, file=":memory:", answers=None):
        self.db = sqlite3.connect(file, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.answers = answers or json.loads((HERE / "answers.json").read_text(encoding="utf-8"))
        self.coming = []  # rows of RankRoute's files that have not happened yet
        saved = self.one("SELECT now FROM clock")
        self.now = when(saved["now"]) if saved else None

    def all(self, sql, *values):
        return self.db.execute(sql, values).fetchall()

    def one(self, sql, *values):
        return self.db.execute(sql, values).fetchone()

    def student(self, student_id):
        return self.one("SELECT * FROM students WHERE id = ?", student_id)

    def update(self, student_id, **changes):
        columns = ", ".join(f"{column} = ?" for column in changes)
        self.db.execute(f"UPDATE students SET {columns} WHERE id = ?", (*changes.values(), student_id))

    # ---------- RankRoute's own files, which are only ever read ----------

    def connect(self, folder):
        """Line up the rows of the three files, so each one arrives when it really happened."""
        for kind, name, date_column in (("enquiry", "enquiries", "created_at"), ("call", "calls", "called_at"),
                                        ("admission", "admissions", "admitted_at")):
            with open(Path(folder) / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
                rows = [{column: value or "" for column, value in row.items() if column} for row in csv.DictReader(f)]
            for row in rows:
                if kind == "enquiry":
                    self.add_counsellor(row["assigned_to"].strip(), row["centre"].strip())
                try:
                    at = when(row[date_column])
                except ValueError:
                    self._set_aside(row, "The date could not be read")
                    continue
                if kind == "enquiry" or self.now is None or at > self.now:
                    self.coming.append((at, kind, row))
        self.coming.sort(key=lambda item: item[0])
        if self.now is None:
            self.now = self.coming[0][0]

    def add_counsellor(self, name, centre):
        if name and centre:
            self.db.execute("INSERT OR IGNORE INTO counsellors (name, centre) VALUES (?, ?)", (name, centre))

    def _set_aside(self, row, why):
        self.db.execute("INSERT OR IGNORE INTO problems VALUES (?, ?)", (", ".join(filter(None, row.values())), why))

    def advance(self, to):
        """Move the clock forward and let everything due by then happen, in order."""
        if to < self.now:
            raise ValueError("The clock can only move forward")
        while self.coming and self.coming[0][0] <= to:
            at, kind, row = self.coming.pop(0)
            self._move_clock(max(at, self.now))  # a row added late is handled now, not in the past
            if kind == "enquiry":
                try:
                    self._receive(row)
                except ValueError as error:
                    self._set_aside(row, str(error))
            elif kind == "call":
                enquiry = self.one("SELECT student_id FROM enquiries WHERE id = ?", row["enquiry_id"])
                if enquiry:
                    self._record_call(enquiry["student_id"], row["counsellor"], row["result"])
            else:
                self._joined(row)
        self._move_clock(to)
        self.db.commit()

    def _move_clock(self, to):
        self._send_due(to)
        new_day = to.date() != self.now.date()
        self.now = to
        self.db.execute("DELETE FROM clock")
        self.db.execute("INSERT INTO clock VALUES (?)", (stamp(to),))
        if new_day:
            self._cover_absences()

    # ---------- a new enquiry ----------

    def receive(self, name, phone, centre, course, source="", note=""):
        """An enquiry typed into our form. Returns the student's id."""
        number = self.one("SELECT count(*) AS n FROM enquiries WHERE id LIKE 'NEW%'")["n"] + 1
        student_id = self._receive({
            "enquiry_id": f"NEW{number:04}", "student_name": name, "phone": phone, "centre": centre, "course": course,
            "source": source, "note": note, "assigned_to": "", "created_at": stamp(self.now)})
        self._send_due(self.now)
        self.db.commit()
        return student_id

    def _receive(self, row):
        phone, first_name = student_key(row["phone"], row["student_name"])
        centre, course, note = row["centre"].strip(), row["course"].strip() or "our courses", row["note"].strip()[:1000]
        if not self.one("SELECT 1 FROM counsellors WHERE centre = ?", centre):
            raise ValueError(f"There is no centre called '{centre}'")
        if not row["enquiry_id"].strip():
            raise ValueError("The enquiry_id is missing")
        seen = self.one("SELECT s.* FROM enquiries e JOIN students s ON s.id = e.student_id WHERE e.id = ?", row["enquiry_id"])
        if seen:
            if (seen["phone"], seen["first_name"]) != (phone, first_name):
                raise ValueError("Another student already has this enquiry_id")
            return seen["id"]  # the system sometimes writes the same enquiry twice

        known = self.one("SELECT * FROM students WHERE phone = ? AND first_name = ?", phone, first_name)
        if known:  # the same student again: keep the conversation and the counsellor
            student_id = known["id"]
            self.update(student_id, course=course, enquired_at=row["created_at"])
            if not known["hold"]:
                self.update(student_id, call_at=stamp(next_open(self.now)))
            joined_this = known["closed_why"] == JOINED and known["course"] == course
            if not known["stopped"] and not joined_this:  # a form alone does not undo a STOP
                self.update(student_id, closed_why="")
                self._reopen(student_id)
        else:
            assigned = row["assigned_to"].strip()
            owner = assigned if assigned and not self.is_away(assigned) else self._pick_counsellor(centre)
            student_id = self.db.execute(
                "INSERT INTO students (phone, first_name, name, centre, course, enquired_at, owner, moved_from, call_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (phone, first_name, " ".join(row["student_name"].split())[:80], centre, course, row["created_at"], owner,
                 assigned if assigned != owner else "", stamp(next_open(self.now)))).lastrowid
        self.db.execute("INSERT INTO enquiries VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (row["enquiry_id"], student_id, centre, course, row["source"], note, row["created_at"]))
        if note:
            self._remember(student_id, note, self._read(note), from_chat=False)

        if not known:
            self._queue(student_id, "hello")
        elif not self._wrote_since(student_id, self.now - REMIND_AFTER):
            self._queue(student_id, "hello_again")
        return student_id

    def _reopen(self, student_id):
        """Back on a counsellor's list, but not the list of someone who is away."""
        s = self.student(student_id)
        self.update(student_id, status="open")
        if self.is_away(s["owner"]):
            self._move(s)

    def _wrote_since(self, student_id, moment):
        """True if we have written to this student since then, or are about to."""
        return bool(self.one("SELECT 1 FROM messages WHERE student_id = ? AND who != 'student'"
                             " AND (sent_at IS NULL OR sent_at > ?)", student_id, stamp(moment)))

    def note(self, student_id):
        """What the student wrote on their latest form."""
        return self.one("SELECT note FROM enquiries WHERE student_id = ? ORDER BY created_at DESC", student_id)["note"]

    # ---------- messages RankRoute starts ----------

    def _queue(self, student_id, kind, text="", due=None, who="assistant"):
        started = kind not in ANSWERS_TO_A_FORM
        self.db.execute("INSERT INTO messages (student_id, who, kind, text, started, due) VALUES (?, ?, ?, ?, ?, ?)",
                        (student_id, who, kind, text, started, stamp(due or self.now)))

    def _send_due(self, to):
        """The only place where a message RankRoute starts is sent."""
        while True:
            m = self.one("SELECT * FROM messages WHERE sent_at IS NULL AND due <= ? ORDER BY due, id", stamp(to))
            if not m:
                return
            at, s = when(m["due"]), self.student(m["student_id"])
            may_go_at_night = m["kind"] in ANSWERS_TO_A_FORM and self._just_wrote(s, at)
            if self.why_not_send(s, m["kind"]):
                self.db.execute("DELETE FROM messages WHERE id = ?", (m["id"],))
            elif is_quiet(at) and not may_go_at_night:
                self.db.execute("UPDATE messages SET due = ? WHERE id = ?", (stamp(next_allowed(at)), m["id"]))
            else:
                self.db.execute("UPDATE messages SET sent_at = ?, text = ? WHERE id = ?",
                                (stamp(at), m["text"] or self._compose(s, m["kind"]), m["id"]))
                if m["kind"] == "hello":
                    self._queue(s["id"], "reminder", due=at + REMIND_AFTER)

    def _just_wrote(self, s, at):
        """True if the student sent a form or a message in the last hour."""
        chat = self.one("SELECT max(sent_at) AS at FROM messages WHERE student_id = ? AND who = 'student'", s["id"])["at"]
        last = max(when(s["enquired_at"]), when(chat or s["enquired_at"]))
        return at - last < JUST_WROTE

    def why_not_send(self, s, kind):
        """Why this message must not be sent, or "" if it may."""
        if s["stopped"]:
            return "The student asked us to stop"
        if kind not in ANSWERS_TO_A_FORM and self.started(s["id"]) >= MAX_STARTED:
            return f"RankRoute has already started {MAX_STARTED} messages"
        if s["closed_why"] == JOINED and (s["status"] == "closed" or kind != "counsellor"):
            return "The student has already joined"
        if kind == "counsellor":
            return ""
        if s["status"] == "closed":
            return "The conversation is closed"
        if s["urgent"] and kind != "hello":
            return "A person is looking after this student"
        if kind in ("hello", "reminder") and self._has_written(s["id"]):
            return "We are already talking"
        if kind == "reminder" and (s["hold"] == CHOSE or s["contact"] == "write"):
            return "The student has already told us what they want"
        return ""

    def started(self, student_id):
        return self.one("SELECT count(*) AS n FROM messages WHERE student_id = ? AND started = 1 AND sent_at IS NOT NULL",
                        student_id)["n"]

    def _has_written(self, student_id):
        return bool(self.one("SELECT 1 FROM messages WHERE student_id = ? AND who = 'student'", student_id))

    def _compose(self, s, kind):
        if kind == "hello":
            note = self.note(s["id"])
            return self._first_reply(s, self._read(note) if note else Message())
        return self._say(s, kind)

    # ---------- the student writes ----------

    def student_says(self, student_id, text):
        """Answer at once, at any hour: a direct answer is not a message RankRoute started."""
        text = text.strip()[:1000]
        if not text:
            raise ValueError("Please write a message first")
        before = self.student(student_id)
        asked = before["asked"].split(",")[-1]
        m = self._read(text, asked)
        self._remember(student_id, text, m, from_chat=True)
        s = self.student(student_id)
        self._log(student_id, "student", text)
        if not (s["stopped"] and m.small_talk):  # "ok" after STOP needs no reply
            self._log(student_id, "assistant", self._reply(s, m))
        self.db.commit()

    def _log(self, student_id, who, text):
        self.db.execute("INSERT INTO messages (student_id, who, kind, text, due, sent_at) VALUES (?, ?, 'answer', ?, ?, ?)",
                        (student_id, who, text, stamp(self.now), stamp(self.now)))

    def _read(self, text, asked=""):
        return read_message(text, self.answers, self.now, asked)

    def _needs_person(self, m):
        answers = [self.answers[topic] for topic in m.topics]
        return m.unclear or any(a.get("counsellor") or a.get("sample") or not a["en"] for a in answers)

    def _remember(self, student_id, text, m, from_chat):
        """Save what the message told us. This says nothing to the student."""
        s, change = self.student(student_id), {}
        if m.hindi or len(text.split()) > 3:
            change["hindi"] = int(m.hindi)
        reopen = m.danger
        if m.danger:
            change.update(urgent=1, waiting=int(from_chat or s["waiting"]))
        elif m.ending:
            change.update(stopped=1, waiting=0, hold="", call_after="")
            if not s["urgent"]:  # a student in danger stays on the list even after STOP
                change.update(status="closed", closed_why=m.ending)
        else:
            if m.student_class:
                change["class"] = m.student_class
            if m.speak_to or s["speak_to"] in m.not_to:
                change["speak_to"] = m.speak_to
            if m.no_call:
                change.update(contact="write", call_at=stamp(next_open(self.now)), hold="", call_after="")
            if m.wants_call:
                change["stopped"] = 0
                if from_chat:
                    change["contact"] = "call"
            if change.get("contact", s["contact"]) == "call":
                change.update(self._when_to_call(s, m))
            if self._needs_person(m):
                change["questions"] = f"{s['questions']}\n{text}".strip()
            if self._needs_person(m) or m.wants_call:
                change["waiting"] = int(from_chat or s["waiting"])
                reopen = m.wants_call or from_chat or not s["stopped"]
        if change:
            self.update(student_id, **change)
        if reopen:
            self._reopen(student_id)

    def _when_to_call(self, s, m):
        """What a message changes about the time of the call."""
        if m.time == CLOSED:  # such as "after 9 pm". We ask for another time, and wait a day for the answer
            return dict(call_at=stamp(next_open(self.now + timedelta(days=1))), hold=ASKED, call_after="")
        if m.ask_first:
            return dict(call_at=stamp(next_open(self.now)), hold=ASK_FIRST)
        if m.time:
            after = f"{m.time:%H:%M}" if m.time > self.now else ""
            return dict(call_at=stamp(m.time), hold=CHOSE, call_after=after if m.wants_call else s["call_after"])
        if m.later:
            return dict(call_at=stamp(next_open(self.now + RETRY_AFTER)), hold=BUSY)
        if m.speak_to and s["hold"] == CHOSE:
            return {}  # "call my father" changes whom we call, not when
        if m.wants_call or (self._needs_person(m) and not s["hold"]):  # they are at their phone now
            return dict(call_at=stamp(next_open(self.now)), hold="", call_after="")
        return {}

    # ---------- what the assistant answers ----------

    def _say(self, s, key, **words):
        return say(key, s["hindi"], first=s["name"].split()[0], course=s["course"], centre=s["centre"], owner=s["owner"], **words)

    def _first_reply(self, s, m):
        if s["urgent"]:
            return self._danger(s, "danger")
        m.wants_call = s["contact"] == "call"
        parts = [self._say(s, "hello"), self._reply(s, m)]
        if not m.unclear:  # that reply already mentions STOP
            parts.append(self._say(s, "how_to_reply"))
        return " ".join(parts)

    def _reply(self, s, m):
        if m.danger:
            return self._danger(s, "danger")
        if s["urgent"]:
            return self._danger(s, "danger_again")
        if m.ending or (s["stopped"] and m.no_call):
            return self._say(s, "goodbye")

        parts, samples, unknown = [], [], []
        for topic in m.topics:
            answer = self.answers[topic]
            sentence = answer["hi" if s["hindi"] else "en"]
            if not sentence:
                unknown.append(topic)
                continue
            sentence = fill(sentence, owner=s["owner"], course=s["course"])
            if answer.get("sample"):
                samples.append(sentence)
            else:
                parts.append(sentence)
        if samples:  # a sample never goes out without saying so
            parts.append(self._say(s, "sample", facts=" ".join(samples)))
        if unknown:
            parts.append(self._say(s, "not_approved", topics=(" aur " if s["hindi"] else " and ").join(unknown)))
        if m.unclear:
            return " ".join([*parts, self._say(s, "unclear")])  # no question from us: they may be upset
        return " ".join([*parts, *self._next_step(s, m)]) or self._say(s, "anything_else")

    def _danger(self, s, key):
        """The helpline, and the truth about when a person will read this."""
        return f"{self._say(s, key)} {self._say(s, 'person_now' if is_open(self.now) else 'person_later')}"

    def _next_step(self, s, m):
        """Say what happens next, then ask one question at most, and never the same one twice."""
        parts, asked = [], s["asked"].split(",")
        if m.student_class:
            parts.append(self._say(s, "noted_class", class_name=class_name(m.student_class)))
        if m.time == CLOSED:
            self.update(s["id"], asked=f"{s['asked']},time")
            return [*parts, self._say(s, "time_closed")]
        if m.no_call or (m.time and s["contact"] == "write"):
            parts.append(self._say(s, "will_write"))
        elif m.wants_call or m.time:
            parts.append(self._say(s, "will_call", who=self._who(s), time=self._call_time(s)))

        if s["stopped"] or s["closed_why"] == JOINED:
            return parts  # they get an answer, but no more questions from us
        wants_time = s["contact"] == "call" and s["hold"] != CHOSE
        if m.later and wants_time:  # they are busy now, so this matters more than their class
            question = "time"
        elif not s["class"] and "class" not in asked:
            question = "class"
        elif wants_time and "time" not in asked and not m.wants_call:
            question = "time"
        else:
            return parts
        self.update(s["id"], asked=f"{s['asked']},{question}")
        return [*parts, self._say(s, f"ask_{question}")]

    def _who(self, s):
        if not s["speak_to"]:
            return "aap" if s["hindi"] else "you"
        if s["hindi"]:
            return ("aapki " if s["speak_to"] == "mother" else "aapke ") + s["speak_to"]
        return "your " + s["speak_to"]

    def _call_time(self, s):
        at = self.contact_at(s)
        if at <= self.now:
            return "jaldi" if s["hindi"] else "as soon as they are free"
        day, clock = f"{at:%A} {at.day} {at:%B}", f"{at:%I:%M %p}".lstrip("0").lower()
        return f"{day}, {clock} ke baad" if s["hindi"] else f"on {day}, from {clock}"

    # ---------- what the counsellor does ----------

    def contact_at(self, s):
        """When a counsellor should contact this student. Only a student in danger cannot wait until we open."""
        return self.now if s["urgent"] else next_open(max(self.now, when(s["call_at"])), s["call_after"])

    def why_not_call(self, s):
        """Why a counsellor must not call this student now, or "" if they may."""
        if s["urgent"]:
            return ""
        if s["stopped"]:
            return "The student asked us to stop"
        if s["status"] == "closed" and s["closed_why"] == JOINED:
            return "The student has already joined"
        if s["contact"] == "write":
            return "The student asked us not to call"
        if s["status"] == "closed":
            return "We have already spoken to them"
        if not is_open(self.now):
            return "The centre is closed"
        if s["hold"] == ASK_FIRST or self.contact_at(s) > self.now:
            return s["hold"] or "We tried less than two hours ago"
        return ""

    def record_call(self, student_id, result):
        """A call from our screen. Calls in RankRoute's files have already happened, so they skip this check."""
        s = self.student(student_id)
        reason = self.why_not_call(s)
        if result == "they_called":  # a student may call us at any time, but a second click is not a second call
            reason = "This call is already in the list of calls" if self._just_spoke(s) else ""
        if reason:
            raise ValueError(f"Not saved. {reason}")
        self._record_call(student_id, s["owner"], result)
        self._send_due(self.now)
        self.db.commit()

    def _just_spoke(self, s):
        """True if we saved a talk with this student at this very moment, and nothing has reopened it since."""
        return s["status"] == "closed" and bool(self.one(
            "SELECT 1 FROM calls WHERE student_id = ? AND called_at = ? AND result IN ('connected', 'they_called')",
            s["id"], stamp(self.now)))

    def _record_call(self, student_id, counsellor, result):
        if result not in ("connected", "they_called", "no_answer", "busy", "wrong_number"):
            raise ValueError(f"There is no call result '{result}'")
        s = self.student(student_id)
        self.db.execute("INSERT INTO calls VALUES (?, ?, ?, ?)", (student_id, counsellor, stamp(self.now), result))
        self.db.execute("UPDATE counsellors SET last_active = ? WHERE name = ?", (stamp(self.now), counsellor))
        if result in ("connected", "they_called"):
            self.update(student_id, questions="", waiting=0, urgent=0, hold="", call_after="")
            self._close(s, "Spoke to a counsellor")
        elif result == "wrong_number":
            self.update(student_id, status="closed", closed_why="Wrong number", stopped=1, waiting=0)
        else:
            self.update(student_id, call_at=stamp(next_open(self.now + RETRY_AFTER, s["call_after"])),
                        hold=CHOSE if s["call_after"] else "")  # "after 6 pm" still counts the next day
            told = self.one("SELECT 1 FROM messages WHERE student_id = ? AND kind = 'missed_call'", student_id)
            if not told and s["contact"] == "call":
                self._queue(student_id, "missed_call")

    def counsellor_says(self, student_id, text):
        """A counsellor's own message. It is a direct answer only if the student is waiting for one."""
        text, s = text.strip()[:1000], self.student(student_id)
        if not text:
            raise ValueError("Please write a message first")
        if s["waiting"]:
            if is_quiet(self.now) and not s["urgent"] and not self._just_wrote(s, self.now):
                raise ValueError("Not sent. The student wrote more than an hour ago. Please answer after 8 am")
            self._log(student_id, "counsellor", text)
        else:
            reason = self.why_not_send(s, "counsellor")
            if reason:
                raise ValueError(f"Not sent. {reason}")
            self._queue(student_id, "counsellor", text, who="counsellor")
            self._send_due(self.now)
        self.update(student_id, waiting=0, questions="")
        if s["hold"] == ASK_FIRST:
            self.update(student_id, call_at=stamp(next_open(self.now + timedelta(days=1))), hold=WROTE)
        if (s["contact"] == "write" or s["stopped"] or s["closed_why"] == JOINED) and not s["urgent"]:
            self._close(s, "Answered in writing")
        self.db.commit()

    def _close(self, s, why):
        self.update(s["id"], status="closed", closed_why=JOINED if s["closed_why"] == JOINED else why)

    def _joined(self, row):
        try:
            phone, first_name = student_key(row["phone"], row["student_name"])
        except ValueError:
            return
        self.db.execute("UPDATE students SET status = 'closed', closed_why = ?, waiting = 0, questions = ''"
                        " WHERE phone = ? AND first_name = ? AND urgent = 0", (JOINED, phone, first_name))

    # ---------- counsellors who are away ----------

    def is_away(self, name):
        """Marked as away, or silent for days while colleagues at the same centre keep calling.

        The centre head is not a counsellor, so this says "away" and students go back when someone returns.
        """
        c = self.one("SELECT * FROM counsellors WHERE name = ?", name)
        if not c or c["marked_away"]:
            return True
        latest = self.one("SELECT max(last_active) AS at FROM counsellors WHERE centre = ?", c["centre"])["at"]
        return bool(c["last_active"]) and working_days_between(when(c["last_active"]), when(latest)) >= AWAY_AFTER

    def set_away(self, name, away):
        self.db.execute("UPDATE counsellors SET marked_away = ? WHERE name = ?", (int(away), name))
        if not away:  # back at work counts as active from now
            self.db.execute("UPDATE counsellors SET last_active = ? WHERE name = ?", (stamp(self.now), name))
        self._cover_absences()
        self.db.commit()

    def _pick_counsellor(self, centre):
        """Whoever is working at this centre and has the fewest open students."""
        present = [c["name"] for c in self.all("SELECT name FROM counsellors WHERE centre = ? ORDER BY name", centre)
                   if not self.is_away(c["name"])]
        load = {row["owner"]: row["n"] for row in
                self.all("SELECT owner, count(*) AS n FROM students WHERE status = 'open' GROUP BY owner")}
        return min(present, key=lambda name: load.get(name, 0), default=CENTRE_HEAD)

    def _cover_absences(self):
        """Give the open students of anyone who is away to a colleague at the same centre."""
        for row in self.all("SELECT DISTINCT owner FROM students WHERE status = 'open'"):
            if not self.is_away(row["owner"]):
                continue
            for s in self.all("SELECT * FROM students WHERE status = 'open' AND owner = ?", row["owner"]):
                self._move(s)

    def _move(self, s):
        new_owner = self._pick_counsellor(s["centre"])
        if new_owner != s["owner"]:
            self.update(s["id"], owner=new_owner, moved_from=s["owner"])

    # ---------- the counsellors' list ----------

    def list_for(self, centre):
        """Open students, in the order to contact them. A first call comes before a second try."""
        tried = {row["id"] for row in self.all("SELECT s.id FROM students s JOIN calls c ON c.student_id = s.id"
                                               " WHERE s.status = 'open' AND s.centre = ? AND c.called_at >= s.enquired_at", centre)}

        def order(s):
            time_is_today = s["hold"] and when(s["call_at"]).date() == self.now.date()
            expecting_us = s["waiting"] or time_is_today
            return (not s["urgent"],                             # False comes before True, so urgent is first
                    self.contact_at(s),                          # then those we may contact now
                    not expecting_us,                            # then those waiting for us,
                    s["call_at"] if expecting_us else "",        # the longest wait first
                    s["id"] in tried,                            # then a first call before a second try
                    -when(s["enquired_at"]).timestamp())         # and the newest first

        return sorted(self.all("SELECT * FROM students WHERE status = 'open' AND centre = ?", centre), key=order)

    def hints(self, s):
        """Short notes for the counsellor, so the student does not have to explain twice."""
        hints = []
        if s["urgent"]:
            hints.append("URGENT: may be in danger. Tell the centre head and contact them now. Do not talk about courses.")
        if s["hold"] == CHOSE and when(s["call_at"]) + timedelta(hours=1) < self.now:
            hints.append("Late: they chose a time and it has passed")
        if s["contact"] == "write":
            hints.append("Do NOT call. Write to them")
        if s["speak_to"]:
            hints.append(f"Speak to: {s['speak_to']}")
        if s["class"]:
            hints.append(class_name(s["class"]))
        if course_doubt(s["class"], s["course"]):
            hints.append(f"Check the course: {s['course']} may not suit {class_name(s['class'])}")
        if s["closed_why"] == JOINED:
            hints.append("Already joined RankRoute. Only answer the question")
        if s["stopped"]:
            hints.append("Asked us to stop earlier. Only answer what they ask, in writing")
        for other in self.all("SELECT name FROM students WHERE phone = ? AND id != ?", s["phone"], s["id"]):
            hints.append(f"Shares a phone with {other['name']}, perhaps family")
        asked_for = {f"{e['course']} at {e['centre']}" for e in
                     self.all("SELECT course, centre FROM enquiries WHERE student_id = ?", s["id"])}
        if len(asked_for) > 1:
            hints.append("Asked about: " + ", ".join(sorted(asked_for)))
        last = self.one("SELECT text FROM messages WHERE student_id = ? AND who = 'student' ORDER BY id DESC", s["id"])
        if last:
            hints.append(f'Last said: "{last["text"]}"')
        if s["moved_from"]:
            hints.append(f"Moved from {s['moved_from']}")
        return hints

    def chat(self, student_id):
        return self.all("SELECT * FROM messages WHERE student_id = ? ORDER BY sent_at IS NULL, sent_at, id", student_id)
