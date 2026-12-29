"""Works out every number used in the one page, the README and the slides, straight from the data pack.

Run:  python analysis.py
"""
import csv
from collections import Counter, defaultdict
from math import ceil
from statistics import mean, median

from desk import HERE, when
from rules import is_open, is_quiet, student_key

WAITS = ((0, 1), (1, 4), (4, 24), (24, 48), (48, 10_000))  # hours until the first call
COUNSELLORS, WORKING_DAYS = 18, 24                         # 2 to 28 November, without Sundays
ADMISSION_WORTH = 46_900
PILOT = ("MG Road", "College Street", "Ring Road")


def read(name):
    with open(HERE / "data" / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_enquiries():
    """One row per enquiry. The system repeats 54 rows, so only the first of each is kept."""
    rows = {}
    for row in read("enquiries"):
        rows.setdefault(row["enquiry_id"], row)
    return rows


def read_students(enquiries, calls, admissions):
    """One record per student, even if they enquired twice."""
    calls_for = defaultdict(list)
    for call in calls:
        calls_for[call["enquiry_id"]].append(when(call["called_at"]))
    joined = {student_key(a["phone"], a["student_name"]) for a in admissions}

    rows_of = defaultdict(list)
    for row in sorted(enquiries.values(), key=lambda row: row["created_at"]):
        rows_of[student_key(row["phone"], row["student_name"])].append(row)

    students = []
    for key, rows in rows_of.items():
        arrived = when(rows[0]["created_at"])
        first_call = min((at for row in rows for at in calls_for[row["enquiry_id"]]), default=None)
        students.append({
            **rows[0], "rows": rows, "arrived": arrived, "joined": key in joined,
            "wait": (first_call - arrived).total_seconds() / 3600 if first_call else None})
    return students


def join_rate(students):
    return 100 * mean(s["joined"] for s in students)


def share(students, test):
    return 100 * mean(bool(test(s)) for s in students)


def called(students, low, high=10_000):
    """Students whose first call came between low and high hours after they enquired."""
    return [s for s in students if s["wait"] is not None and low <= s["wait"] < high]


def fast_and_slow(students):
    return f"called within 4 hours {join_rate(called(students, 0, 4)):.1f}% joined, later {join_rate(called(students, 4)):.1f}%"


def delay(students):
    print("DELAY: hours until the first call, students, joined, and lost to another institute")
    for low, high in WAITS:
        group = called(students, low, high)
        lost = [s["lost_reason"] for s in group if not s["joined"]]
        print(f"  {low} to {high}: {len(group)}, {join_rate(group):.1f}%, {100 * lost.count('Joined another institute') / len(lost):.0f}%"
              f"  (fees too high: {100 * lost.count('Fees too high') / len(lost):.0f}%)")
    never = [s for s in students if s["wait"] is None]
    print(f"  never called: {len(never)}, {join_rate(never):.1f}%")
    print(f"  usual wait {median(s['wait'] for s in students if s['wait'] is not None):.1f} hours,"
          f" called within an hour {share(students, lambda s: s['wait'] is not None and s['wait'] < 1):.0f}%")

    in_hours = [s for s in students if is_open(s["arrived"])]
    print(f"  everyone: {fast_and_slow(students)}")
    print(f"  enquired in working hours: {fast_and_slow(in_hours)}")
    gaps = []
    for column in ("centre", "course", "source"):
        for value in {s[column] for s in students}:
            group = [s for s in students if s[column] == value]
            gaps.append(join_rate(called(group, 0, 4)) / join_rate(called(group, 4)))
    print(f"  in every centre, course and source, early calls did at least {min(gaps):.1f} times as well")


def why_late(students, enquiries, calls):
    print("WHY CALLS ARE LATE")
    in_hours = [s for s in students if is_open(s["arrived"])]
    print(f"  enquired when centres were closed {share(students, lambda s: not is_open(s['arrived'])):.0f}%,"
          f" between 9 pm and 8 am {share(students, lambda s: is_quiet(s['arrived'])):.0f}%")
    print(f"  enquired in working hours and called within an hour {share(in_hours, lambda s: s['wait'] is not None and s['wait'] < 1):.0f}%")

    first_call = {}
    for call in sorted(calls, key=lambda call: call["called_at"]):
        first_call.setdefault(call["enquiry_id"], call["called_at"])
    in_period = [c for c in calls if c["called_at"] < "2026-11-29"]
    first_calls = sum(at < "2026-11-29" for at in first_call.values())
    print(f"  a counsellor's day: {', '.join(f'{n / COUNSELLORS / WORKING_DAYS:.1f}' for n in (1288, 1905, 2488))} new enquiries as ads grew,"
          f" {len(in_period) / COUNSELLORS / WORKING_DAYS:.1f} calls, {100 * (1 - first_calls / len(in_period)):.0f}% of them repeats,"
          f" {sum(int(c['seconds']) for c in in_period) / 60 / COUNSELLORS / WORKING_DAYS:.0f} minutes of talking")
    waiting = [sum(e["assigned_to"] != "Thomas" and e["created_at"] <= f"2026-11-{day} 19" < first_call.get(e["enquiry_id"], "3")
                   for e in enquiries.values()) for day in ("07", "14", "21", "28")]
    print(f"  waiting for a first call on Saturdays at 7 pm, without Thomas's students: {waiting}")

    last_call = max(when(c["called_at"]) for c in calls if c["counsellor"] == "Thomas")
    later = [s for s in students if s["assigned_to"] == "Thomas" and s["arrived"] > last_call]
    given = sum(e["assigned_to"] == "Thomas" and when(e["created_at"]) > last_call for e in enquiries.values())
    print(f"  Thomas's last call {last_call:%d %B}. After that: {given} enquiries, {len(later)} new students,"
          f" {sum(s['wait'] is None for s in later)} never called, {sum(s['joined'] for s in later)} joined")

    twice = [s for s in students if len(s["rows"]) > 1]
    print(f"  enquired twice {len(twice)}, given two counsellors {sum(len({r['assigned_to'] for r in s['rows']}) > 1 for s in twice)}")
    no_call = [e["enquiry_id"] for e in enquiries.values() if e["note"].startswith("Do not call")]
    print(f"  asked us not to call {len(no_call)}, called anyway {sum(key in first_call for key in no_call)}")
    hours = Counter(s["arrived"].hour for s in students)
    print(f"  students by hour of the day: {[hours[h] for h in range(24)]}")


def ruled_out(students):
    print("RULED OUT: Instagram enquiries are a waste")
    instagram = [s for s in students if s["source"] == "Instagram ad"]
    others = [s for s in students if s["source"] != "Instagram ad"]
    for name, group in (("Instagram", instagram), ("others", others)):
        print(f"  {name}: joined {join_rate(group):.1f}%, enquired when closed {share(group, lambda s: not is_open(s['arrived'])):.0f}%,"
              f" {fast_and_slow(group)} ({len(called(group, 0, 4))} called within 4 hours)")


def money(students):
    print("MONEY AND TARGET")
    needed = ceil(0.15 * 2488) - 252
    print(f"  admissions needed for 15%: {needed} more, worth Rs {needed * ADMISSION_WORTH / 1e5:.0f} lakh")
    print(f"  ads per admission: {', '.join(f'Rs {cost / joined:.0f}' for cost, joined in ((2e5, 229), (4e5, 241), (6e5, 252)))};"
          f" at 15% Rs {6e5 / (252 + needed):.0f}")
    print(f"  the last Rs 2 lakh came with {252 - 241} more admissions, Rs {2e5 / (252 - 241):.0f} each")
    pilot = [s for s in students if s["centre"] in PILOT]
    rest = [s for s in students if s["centre"] not in PILOT]
    print(f"  test centres: {len(pilot)} students, {join_rate(pilot):.1f}% joined; the other three: {len(rest)}, {join_rate(rest):.1f}%")


def main():
    enquiries, calls, admissions = read_enquiries(), read("calls"), read("admissions")
    students = read_students(enquiries, calls, admissions)
    joined = sum(s["joined"] for s in students)
    phones = Counter(student_key(s["phone"], s["student_name"])[0] for s in students)
    print(f"{len(read('enquiries'))} rows, {len(enquiries)} enquiries, {len(students)} students, {joined} joined"
          f" ({join_rate(students):.1f}%), {len(admissions) - joined} admissions with no enquiry")
    print(f"{sum(n > 1 for n in phones.values())} phones are shared by two students")
    delay(students)
    why_late(students, enquiries, calls)
    ruled_out(students)
    money(students)


if __name__ == "__main__":
    main()
