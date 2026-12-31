"""The screens. Run  python app.py  and open http://127.0.0.1:8000

Three pages: the enquiry form, one student's chat next to what the counsellor sees, and the counsellors' list.
Everything a person typed goes through e() before it is shown.
"""
import sys
from datetime import datetime, timedelta
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, quote, urlsplit

from desk import HERE, MAX_STARTED, Desk, when
from rules import is_open, is_quiet, next_allowed

DB_FILE = HERE / "rankroute.db"
DEMO_START = datetime(2026, 11, 27, 11)  # a Friday inside the data pack
COURSES = ("Class 10 foundation", "JEE one-year", "JEE two-year", "NEET one-year", "NEET two-year")
SOURCES = ("Website", "Google ad", "Instagram ad", "Referral")
PORT = 8000
LOCK = Lock()  # one request at a time, so two clicks cannot create the same student twice

CSS = """
:root { --green: #1f5b4b; --pale: #f1f5f3; --line: #d3dcd8; --soft: #57625e; --red: #a00000; }
body { font: 16px/1.5 "Segoe UI", Arial, sans-serif; color: #1f2624; margin: 0; overflow-wrap: anywhere; }
nav, .clock, main { padding: 12px max(20px, calc(50% - 570px)); }
nav { background: var(--green); display: flex; flex-wrap: wrap; gap: 4px 28px; align-items: baseline; }
nav, nav a { color: white; } nav strong { font: 24px Cambria, Georgia, serif; }
.clock { background: var(--pale); border-bottom: 1px solid var(--line); display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.clock span { margin-right: auto; }
h1, h2 { font-family: Cambria, Georgia, serif; font-weight: normal; }
h1 { font-size: 32px; margin: 12px 0; } h2 { font-size: 21px; color: var(--green); margin: 0 0 12px; }
main a { color: var(--green); } small { display: block; color: var(--soft); }
ul { margin: 0 0 16px; padding-left: 20px; }

.columns { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
.columns > * { flex: 1 1 380px; min-width: 0; box-sizing: border-box; border: 1px solid var(--line); border-radius: 10px; padding: 20px 24px; }

label { display: block; margin-top: 14px; } label:first-child { margin-top: 0; }
input, select, textarea, button { font: inherit; color: inherit; background: white; border: 1px solid #84948e; border-radius: 6px; padding: 7px 10px; }
button { color: var(--green); border-color: var(--green); cursor: pointer; } button:hover { background: var(--pale); }
button.main { background: var(--green); color: white; } button.main:hover { background: #174639; }
:focus-visible { outline: 3px solid #84bda9; outline-offset: 1px; }
.wide { width: 100%; box-sizing: border-box; margin-top: 4px; }

.message { width: fit-content; max-width: 88%; box-sizing: border-box; border: 1px solid var(--line); border-radius: 10px;
  padding: 10px 14px; margin: 10px 0; background: var(--pale); white-space: pre-wrap; }
.student { margin-left: auto; background: #d9eae3; }
.counsellor { background: white; border-color: var(--green); }
.not-sent { background: white; border-style: dashed; border-color: #84948e; }

.staff { list-style: none; padding: 0; margin: 16px 0; display: flex; flex-wrap: wrap; gap: 12px; }
.staff li { border: 1px solid var(--line); border-radius: 8px; padding: 6px 6px 6px 14px; } .staff form { display: inline; margin-left: 8px; }
table { border-collapse: collapse; width: 100%; min-width: 900px; table-layout: fixed; }
th, td { border-bottom: 1px solid var(--line); padding: 10px 16px 10px 0; text-align: left; vertical-align: top; }
th { position: sticky; top: 0; background: white; color: var(--soft); font-weight: normal; width: 15%; }
th:nth-child(3) { width: 11%; } th:last-child { width: 44%; }
td ul { margin: 0; }
@media (max-width: 960px) { .table { overflow-x: auto; } }

.alert { color: var(--red); font-weight: bold; }
p.alert, .urgent td, .staff .away { background: #fdf1f0; } p.alert { border: 1px solid #e7c3bf; border-radius: 8px; padding: 10px 14px; }
"""


def open_desk(file):
    desk = Desk(str(file))
    desk.connect(HERE / "data")
    desk.advance(max(desk.now, DEMO_START))
    return desk


def nice(t):
    t = when(t) if isinstance(t, str) else t
    return f"{t:%a} {t.day} {t:%b}, {t.hour % 12 or 12}:{t:%M} {'am' if t.hour < 12 else 'pm'}"


def options(values, chosen=""):
    return "".join(f"<option{' selected' if value == chosen else ''}>{e(value)}</option>" for value in values)


def bullets(lines):
    return "<ul>" + "".join(f"<li{' class=alert' if line.startswith('URGENT') else ''}>{e(line)}</li>" for line in lines) + "</ul>"


def page(desk, title, body, error=""):
    if is_open(desk.now):
        state = "centres open"
    else:
        state = "centres closed" + (", no messages may be started" if is_quiet(desk.now) else "")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{e(title)} - RankRoute</title><style>{CSS}</style></head><body>
<nav><strong>RankRoute</strong> <a href="/">New enquiry</a> <a href="/list">Counsellors' list</a></nav>
<form class="clock" method="post" action="/clock"><span>Demo clock: <strong>{nice(desk.now)}</strong> ({state})</span>
<button name="hours" value="1">+1 hour</button> <button name="hours" value="24">+1 day</button>
<input type="datetime-local" name="to" value="{desk.now:%Y-%m-%dT%H:%M}" aria-label="Move the clock to"> <button>Set</button></form>
<main>
{f'<p class="alert" role="alert">{e(error)}</p>' if error else ''}
<h1>{e(title)}</h1>
{body}
<p><small>This is a simulation. Messages are saved on this laptop and never reach a real phone.</small></p>
</main></body></html>"""


def home_page(desk, error="", typed=None):
    typed = typed or {}
    centres = [row["centre"] for row in desk.all("SELECT DISTINCT centre FROM counsellors ORDER BY centre")]
    latest = "".join(f'<li><a href="/student/{s["id"]}">{e(s["name"])}</a>, {e(s["course"])}, {e(s["centre"])}, {nice(s["enquired_at"])}</li>'
                     for s in desk.all("SELECT * FROM students ORDER BY enquired_at DESC, id DESC LIMIT 8"))
    return page(desk, "Ask about a course", f"""<div class="columns">
<form method="post" action="/enquiry">
<label>Student's name <input class="wide" name="name" value="{e(typed.get('name', ''))}" required maxlength="80"></label>
<label>Mobile number (please make one up, such as 00000 12345)
<input class="wide" name="phone" value="{e(typed.get('phone', ''))}" required></label>
<label>Centre <select class="wide" name="centre">{options(centres, typed.get('centre'))}</select></label>
<label>Course <select class="wide" name="course">{options(COURSES, typed.get('course'))}</select></label>
<label>How did you hear about us? <select class="wide" name="source">{options(SOURCES, typed.get('source'))}</select></label>
<label>Anything you want to tell us? (optional)
<textarea class="wide" name="note" rows="2" maxlength="1000">{e(typed.get('note', ''))}</textarea></label>
<p><button class="main">Send enquiry</button></p></form>
<section><h2>Latest enquiries</h2><ul>{latest}</ul></section></div>""", error)


def message_box(desk, s, m):
    if not m["sent_at"]:
        text = m["text"] or "Our first reply"
        why_not = desk.why_not_send(s, m["kind"])  # the student may have written STOP since then
        state = f"Will not be sent. {why_not}" if why_not else f"Not sent yet. It will go {nice(next_allowed(when(m['due'])))}"
        return f'<div class="message not-sent">{e(text)}<small>{state}</small></div>'
    sender = {"student": s["name"], "assistant": "Assistant", "counsellor": s["owner"]}[m["who"]]
    kind = "" if m["who"] == "student" else ", started by us" if m["started"] else ", direct answer"
    return f'<div class="message {m["who"]}">{e(m["text"])}<small>{e(sender)}, {nice(m["sent_at"])}{kind}</small></div>'


def student_page(desk, s, error=""):
    chat = "".join(message_box(desk, s, m) for m in desk.chat(s["id"]) if m["sent_at"] or m["kind"] != "reminder")
    if s["status"] == "closed":
        state = f"Closed: {s['closed_why']}"
    else:
        state = f"On {s['owner']}'s list. Contact: {contact_time(desk, s)}"
    note = desk.note(s["id"])
    calls = [f"{nice(c['called_at'])}, {c['counsellor']}: {c['result'].replace('_', ' ')}"
             for c in desk.all("SELECT * FROM calls WHERE student_id = ? ORDER BY called_at", s["id"])]
    url = f"/student/{s['id']}"
    return page(desk, s["name"], f"""<p>{e(s['course'])}, {e(s['centre'])}, phone {e(s['phone'])}</p>
<div class="columns">
<section><h2>What the student sees</h2>
{form_message(desk, s)}
{chat}
<form method="post" action="{url}/say"><label>Write as the student
<textarea class="wide" name="text" rows="2" maxlength="1000" required></textarea></label><p><button class="main">Send</button></p></form></section>
<section><h2>What the counsellor sees</h2>
<p><strong>{e(state)}</strong><br>Messages started by RankRoute: {desk.started(s['id'])} of {MAX_STARTED}</p>
{bullets(desk.hints(s))}
{f'<p>Note on the form: "{e(note)}"</p>' if note else ''}
{f"<h2>Needs an answer</h2>{bullets(s['questions'].splitlines())}" if s['questions'] else ''}
{f'<h2>Calls</h2>{bullets(calls)}' if calls else ''}
<form method="post" action="{url}/call">{call_buttons(desk.why_not_call(s))}</form>
<form method="post" action="{url}/reply"><label>Write as {e(s['owner'])}
<textarea class="wide" name="text" rows="2" maxlength="1000" required></textarea></label><p><button>Send</button></p></form></section></div>""", error)


def call_buttons(why_not):
    if why_not:
        return f"""<p><strong>Do not call now.</strong> {e(why_not)}.</p>
<p><button name="result" value="they_called">They called us</button></p>"""
    return """<p>After a call: <button class="main" name="result" value="connected">Spoke to them</button>
<button name="result" value="no_answer">No answer</button> <button name="result" value="wrong_number">Wrong number</button></p>"""


def form_message(desk, s):
    """What the page itself says after the form is sent. It is not a message, so it can be shown at night."""
    if s["urgent"]:
        return ('<p class="alert">If you are in danger, call 112. To talk to someone now, call Tele-MANAS on 14416. '
                'It is free, day and night.</p>')
    if s["status"] == "closed" and s["stopped"]:
        return "<p>We will not call or message this number. To hear from us again, write below, for example: please call me.</p>"
    return "<p>Thank you. We have your enquiry.</p>"


def contact_time(desk, s):
    at = desk.contact_at(s)
    return "now" if at <= desk.now else nice(at)


def list_page(desk, centre):
    centres = [row["centre"] for row in desk.all("SELECT DISTINCT centre FROM counsellors ORDER BY centre")]
    centre = centre if centre in centres else centres[0]
    students = desk.list_for(centre)
    rows = "".join(f"""<tr{' class="urgent"' if s['urgent'] else ''}><td>{contact_time(desk, s)}</td>
<td><a href="/student/{s['id']}">{e(s['name'])}</a><br>{e(s['course'])}</td><td>{e(s['owner'])}</td><td>{nice(s['enquired_at'])}</td>
<td>{bullets(desk.hints(s) + [f'Needs an answer: {q}' for q in s['questions'].splitlines()])}</td></tr>""" for s in students)
    staff = "".join(away_button(desk, c["name"], centre) for c in
                    desk.all("SELECT name FROM counsellors WHERE centre = ? ORDER BY name", centre))
    problems = [f"{p['why']}: {p['row']}" for p in desk.all("SELECT * FROM problems")]
    return page(desk, "Who to contact next", f"""<form method="get" action="/list">Centre
<select name="centre">{options(centres, centre)}</select> <button>Show</button></form>
<ul class="staff">{staff}</ul>
<p>{len(students)} students to contact. Urgent first, then anyone waiting for our answer, then students we have not called yet, newest first.</p>
<div class="table"><table><tr><th>Contact</th><th>Student</th><th>Counsellor</th><th>Enquired</th><th>Good to know</th></tr>{rows}</table></div>
{f'<h2>Rows we could not use</h2>{bullets(problems)}' if problems else ''}""")


def away_button(desk, name, centre):
    away = desk.is_away(name)
    return f"""<li{' class="away"' if away else ''}>{e(name)} is {'away' if away else 'working'}
<form method="post" action="/away"><input type="hidden" name="centre" value="{e(centre)}"><input type="hidden" name="name" value="{e(name)}">
<button name="away" value="{'no' if away else 'yes'}">Mark as {'back' if away else 'away'}</button></form></li>"""


class Handler(BaseHTTPRequestHandler):
    desk = None

    def do_GET(self):
        url = urlsplit(self.path)
        with LOCK:
            if url.path == "/":
                self.show(home_page(self.desk))
            elif url.path == "/list":
                self.show(list_page(self.desk, parse_qs(url.query).get("centre", [""])[0]))
            elif self.student_in(url.path):
                self.show(student_page(self.desk, self.student_in(url.path)))
            else:
                self.send_error(404)

    def do_POST(self):
        length = min(int(self.headers.get("Content-Length") or 0), 20_000)
        form = {key: values[0] for key, values in parse_qs(self.rfile.read(length).decode("utf-8", "replace")).items()}
        with LOCK:
            student = self.student_in(self.path)
            try:
                go_to = self.act(form, student)
            except ValueError as error:  # something typed was not usable: undo, and say why
                self.desk.db.rollback()
                self.show(student_page(self.desk, student, str(error)) if student else home_page(self.desk, str(error), form), 400)
                return
        if go_to:
            self.redirect(go_to)
        else:
            self.send_error(404)

    def act(self, form, student):
        """Do what the form asks. Returns the page to show next, or None if there is no such action."""
        desk, action = self.desk, self.path.rsplit("/", 1)[-1]
        if self.path == "/enquiry":
            student_id = desk.receive(form.get("name", ""), form.get("phone", ""), form.get("centre", ""),
                                      form.get("course", ""), form.get("source", ""), form.get("note", ""))
            return f"/student/{student_id}"
        if self.path == "/clock":
            if form.get("hours"):
                desk.advance(desk.now + timedelta(hours=int(form["hours"])))
            else:
                desk.advance(when(form.get("to", "")))
            return self.page_before()
        if self.path == "/away":
            desk.set_away(form.get("name", ""), form.get("away") == "yes")
            return "/list?centre=" + quote(form.get("centre", ""))
        if student and action == "say":
            desk.student_says(student["id"], form.get("text", ""))
        elif student and action == "reply":
            desk.counsellor_says(student["id"], form.get("text", ""))
        elif student and action == "call":
            desk.record_call(student["id"], form.get("result", ""))
        else:
            return None
        return f"/student/{student['id']}"

    def student_in(self, path):
        """The student in an address such as /student/12 or /student/12/say."""
        parts = path.split("/")
        return self.desk.student(int(parts[2])) if len(parts) > 2 and parts[1] == "student" and parts[2].isdigit() else None

    def page_before(self):
        """Where the clock button was clicked, if it is one of our pages."""
        url = urlsplit(self.headers.get("Referer") or "")
        if url.path == "/list" or self.student_in(url.path) and url.path.count("/") == 2:
            return url.path + (f"?{url.query}" if url.query else "")
        return "/"

    def show(self, html, status=200):
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, to):
        self.send_response(303)
        self.send_header("Location", to)
        self.end_headers()

    def log_message(self, *args):
        pass  # the usual request log would only fill the terminal


def main():
    ThreadingHTTPServer.allow_reuse_address = sys.platform != "win32"  # or Windows lets two copies share the port
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is busy. The app may already be running in another window.")
    if "--fresh" in sys.argv:
        DB_FILE.unlink(missing_ok=True)
    Handler.desk = open_desk(DB_FILE)
    print(f"Open http://127.0.0.1:{PORT}   (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped. Everything is saved. To start the demo again:  python app.py --fresh")
    server.server_close()
    Handler.desk.db.close()


if __name__ == "__main__":
    main()
