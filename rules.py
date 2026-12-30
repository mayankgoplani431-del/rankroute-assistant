"""Rules that need no storage: working hours, phone numbers, and what a message says."""
import re
from dataclasses import dataclass, field
from datetime import timedelta

# ---------- time ----------

OPENS, CLOSES = 10, 19           # counsellors, Monday to Saturday
QUIET_FROM, QUIET_UNTIL = 21, 8  # RankRoute may not start a message in between
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def is_quiet(t):
    return t.hour >= QUIET_FROM or t.hour < QUIET_UNTIL


def next_allowed(t):
    """The first moment, from t onwards, when RankRoute may start a message."""
    if not is_quiet(t):
        return t
    if t.hour >= QUIET_FROM:
        t += timedelta(days=1)
    return t.replace(hour=QUIET_UNTIL, minute=0, second=0)


def is_open(t):
    return t.weekday() < 6 and OPENS <= t.hour < CLOSES


def next_open(t, call_after=""):
    """The first moment, from t onwards, when counsellors are working. With call_after="18:00", not before 6 pm on that day."""
    if not is_open(t):
        if t.hour >= OPENS:
            t += timedelta(days=1)
        if t.weekday() == 6:
            t += timedelta(days=1)
        t = t.replace(hour=OPENS, minute=0, second=0)
    if f"{t:%H:%M}" < call_after:
        t = t.replace(hour=int(call_after[:2]), minute=int(call_after[3:]), second=0)
    return t


def working_days_between(earlier, later):
    days = (later.date() - earlier.date()).days
    return sum((earlier + timedelta(days=d)).weekday() < 6 for d in range(1, days + 1))


# ---------- who is this? ----------

def clean_phone(typed):
    """Return ten digits, however the number was typed."""
    if re.search(r"[^\d+\-().\s]", typed):
        raise ValueError("The phone number has letters or symbols in it")
    digits = re.sub(r"\D", "", typed)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError("The phone number must have 10 digits")
    return digits


def student_key(phone, name):
    """Phone and first name. The phone alone would mix up brothers and sisters."""
    if not name.strip():
        raise ValueError("The student's name is missing")
    return clean_phone(phone), name.split()[0].lower()


# ---------- what does the message say? ----------
# Lists of phrases, in English, Hinglish and a little Hindi. A * means "starts with".
# Whatever is not on these lists goes to a counsellor, so a missing phrase is safe.

DANGER = ("suicid*", "sucide", "kill myself", "end my life", "end it all", "want to die", "wanna die", "feel like dying",
          "dont want to live", "no point in living", "tired of life", "hurt myself", "harm myself", "cut myself",
          "hang myself", "depress*", "hopeless", "worthless", "marna chah*", "mar jau*", "mar jaa*", "jeena nahi",
          "jee nahi", "zeher", "aatmahatya", "आत्महत्या", "मरना", "जीना नहीं")
WORRY = ("tension", "stress*", "pressure", "panic", "scared", "afraid", "alone", "akela", "akeli", "sad", "cry*",
         "ro raha", "ro rahi", "dar lag*", "fail", "failed", "give up", "haar gay*", "thak gay*", "maar denge")

STOP = ("stop", "please stop", "stop please", "stop it", "band karo")  # only as the whole message
ENDINGS = {
    "Asked us to stop": ("stop sending", "stop messag*", "stop texting", "stop contacting", "stop spam*", "unsubscribe", "leave me alone",
                         "dont messag*", "dont text", "dont call or text", "calling and messaging", "calling and texting", "dont send", "dont contact", "dont disturb", "dont bother", "dont call or message",
                         "message mat", "messages mat", "msg mat", "message band", "messages band", "band karo ye*",
                         "remove my number", "delete my number", "delete my details", "delete my data", "number hata*"),
    "Did not enquire": ("wrong number", "wrong person", "galat number", "didnt fill", "didnt enquire", "didnt apply",
                        "never enquired", "never filled", "form nahi bhara"),
    "Joined another institute": ("joined another", "joined other", "joined allen", "joined aakash", "join kar liya", "already joined",
                                 "dusri coaching", "kahin aur admission", "kahi aur admission"),
    "Not interested": ("not interested", "no longer interested", "interested nahi", "interest nahi"),
}
NOT_AN_ENDING = ("not interested in", "friend", "brother", "sister", "bhai", "behen", "left", "chhod*")

NO_CALL = ("dont call", "dont phone", "dont ring", "no call", "no calls", "no phone calls",
           "no need to call", "call mat", "phone mat", "call karo mat", "call na karo", "call na karna", "call na karein",
           "call nahi karna", "call nahi chahiye", "call ki zarurat nahi", "call karne ki zarurat nahi", "mat call",
           "call karna band", "phone karna band", "call band", "कॉल मत", "कॉल करना बंद", "कॉल बंद")
NEVER_CALL = ("stop call*", "only whatsapp", "whatsapp only", "only message", "message only", "just message", "just text",
              "sirf whatsapp", "sirf message")
CALL = ("call", "callback", "phone kar*", "phone me", "ring me", "baat", "talk", "speak", "कॉल", "बात")
NOT_NOW = ("not now", "not today", "abhi nahi", "aaj nahi")
UNTIL = ("before", "by", "till", "until", "tak", "pehle")
LATER = ("busy", "call later", "call me later", "baad me", "baad mein")
NEGATIVE = ("dont", "didnt", "not", "no", "never", "stop", "mat", "na", "nahi", "band", "मत", "ना", "नहीं", "बंद")
NOT_A_REQUEST = ("i will call", "i ll call", "call karunga", "call karungi", "pareshan", "fed up")  # about calls, but not "call me"
PAST = ("tha", "thi", "aaya", "aayi", "yesterday")
PARENTS = {
    "father": ("father", "papa", "dad", "daddy", "पापा", "पिता"),
    "mother": ("mother", "mummy", "mom", "maa", "मम्मी", "माँ"),
    "parents": ("parents", "guardian"),
}
MORNING, AFTERNOON, EVENING = ("morning", "subah"), ("afternoon", "dopahar"), ("evening", "shaam", "sham")
NIGHT = ("night", "tonight", "raat")
SMALL_TALK = set("hi hello hey ok okay thanks thank you so much yes haan ji sir maam mam madam please good great nice "
                 "namaste theek thik hai achha accha dhanyavaad shukriya sure नमस्ते".split())
HINDI = set("hai hain kya kab kaha kahan kaise kitna kitni kitne nahi nahin mat karo karna karni kar mujhe mera meri mere "
            "aap baje baad chahiye milega milegi kaun kaunsa konsa se ko ka ki ke mein hu hoon haan papa shaam subah kal "
            "raha rahi liya batao".split())
QUESTION = ("kya", "kab", "kaise", "how", "what", "when", "which", "can", "will", "milega", "milegi", "hoga")

SAME = {"do not": "dont", "don't": "dont", "did not": "didnt", "didn't": "didnt", "a.m": "am", "p.m": "pm",
        "donot": "dont", "dnt": "dont", "mt": "mat", "matt": "mat", "nhi": "nahi", "nahin": "nahi", "call nai": "call nahi", "bandh": "band",
        "can't talk": "busy", "cant talk": "busy", "cannot talk": "busy", "i am not free": "busy", "free nahi hu": "busy"}
CLASS = re.compile(r" (?:class|std|standard) (\d+|ix|x|xi|xii) | (\d+)(?:th|vi|wi) ")
ROMAN = {"ix": "9", "x": "10", "xi": "11", "xii": "12"}
CLOCK = re.compile(r" (after |before |by |till |at |around |from |between )?(\d\d?)(?::(\d\d))? ?(am|pm|baje|ke baad)?"
                   r"(?= (?!day|din|week|month|year|saal|minute|hour|ghante))")
# "on 2 December", "28/11", "in an hour", "next week": we do not work these out, a counsellor reads them
OTHER_TIME = re.compile(r" (jan|january|feb|february|march|april|june|july|aug|august|sep|sept|september|oct|october|nov|november"
                        r"|dec|december|tarikh|बजे|half|quarter|noon) "
                        r"| (\d+|an?|ek|few|next|agle) (days?|din|weeks?|hafte|hours?|ghante?|ghanta|minutes?) "
                        r"| on (the )?\d\d?(st|nd|rd|th) "
                        r"| \d\d? \d\d? | \d\d?(:| to )\d\d?(:| to | at | )\d")  # 28/11, 28-11-2026, or "28-11 at 4"
CLOSED = "closed"  # they asked for a time when nobody is working


@dataclass
class Message:
    """What we understood from one message."""
    danger: bool = False
    ending: str = ""         # a key of ENDINGS
    no_call: bool = False
    wants_call: bool = False
    later: bool = False
    ask_first: bool = False  # some calls are not wanted, but it is not clear which
    speak_to: str = ""       # a key of PARENTS
    not_to: list = field(default_factory=list)  # keys of PARENTS, for "don't call my father"
    time: object = None      # a datetime, CLOSED or None
    student_class: str = ""
    topics: list = field(default_factory=list)  # keys of answers.json
    hindi: bool = False
    small_talk: bool = False
    unclear: bool = False    # a counsellor must read it


def tidy(text):
    """Small letters, no punctuation, one space between words and one at each end."""
    text = text.lower().replace("\u2019", "'")
    for long, short in SAME.items():
        text = re.sub(rf"\b{re.escape(long)}\b", short, text)
    text = re.sub(r"(\d)\.(\d)", r"\1:\2", text)
    text = re.sub(r"(\d) ?- ?(\d)", r"\1 to \2", text)
    text = re.sub(r"[^\w\s:\u0900-\u097f]", " ", text)
    text = re.sub(r"\bgood (morning|afternoon|evening|night)\b", " ", text)  # a greeting, not a time to call
    return f" {' '.join(text.split())} "


def has(text, phrases):
    return any(f" {p[:-1]}" in text if p.endswith("*") else f" {p} " in text for p in phrases)


def read_message(typed, answers, now, asked=""):
    """Turn a message into a Message. `asked` is our last question, so a bare "11" makes sense."""
    text = tidy(typed)
    words = text.split()
    m = Message(hindi=bool(HINDI & set(words)) or bool(re.search("[\u0900-\u097f]", text)))

    if has(text, DANGER):
        m.danger = True
        return m
    parents = [who for who, names in PARENTS.items() if has(text, names)]
    if not parents:
        m.ending = find_ending(text)
        if m.ending:
            return m

    m.topics = [topic for topic, answer in answers.items() if has(text, answer["words"])]
    m.student_class = find_class(text, asked)
    m.small_talk = set(words) <= SMALL_TALK
    m.later = has(text, LATER)
    if not m.small_talk and "waiting for a call" not in m.topics:
        read_call_wishes(m, text, now, asked, parents)

    understood = m.topics or m.time or m.no_call or m.wants_call or m.later or m.small_talk
    if m.student_class and not has(text, QUESTION):
        understood = True
    if not understood or has(text, WORRY):
        m.unclear = True
    return m


def find_ending(text):
    if text.strip() in STOP:
        return "Asked us to stop"
    if has(text, NOT_AN_ENDING):
        return ""
    return next((reason for reason, phrases in ENDINGS.items() if has(text, phrases)), "")


def read_call_wishes(m, text, now, asked, parents):
    """Call or not, whom, and when. If a "no" is hard to place, a counsellor reads it before anyone calls."""
    if has(text, PAST):
        return  # "kal call aaya tha" is about an old call, not a wish
    other_time = OTHER_TIME.search(text)
    text = CLASS.sub(" ", text)  # so "class 11" is never read as 11 o'clock
    text = re.sub(r" dont (call|phone)( me)? before ", " call after ", text)
    if parents:
        text = re.sub(r" (not me|dont call me|mujhe nahi) ", " ", text)  # "call my father, not me"
    gives_a_time = re.search(r"\d ?(am|pm|baje) ", text) and not m.topics
    about_call = has(text, CALL) or asked == "time" or bool(gives_a_time)
    if parents and has(text, NO_CALL + NEVER_CALL + NEGATIVE) and (about_call or not m.topics):
        m.not_to = list(PARENTS) if "parents" in parents else [*parents, "parents"]
    if has(text, NO_CALL + NEVER_CALL) or about_call and has(text, NOT_NOW):
        not_now = has(text, ("now", "abhi"))
        limited = not_now or find_time(text, now, asked) or find_day(text, now) is not None
        if not parents and (has(text, NEVER_CALL) or not limited):
            m.no_call = True
            return
        if not parents and not other_time:  # "don't call me today", "don't call till Monday"
            m.time = no_call_before(text, now)
            m.later = not_now and not m.time
        if not m.time and not m.later:
            m.ask_first = True
            m.unclear = True
        return
    if has(text, NEGATIVE + NOT_A_REQUEST):
        m.unclear = about_call
        return

    m.time = find_time(text, now, asked) if about_call else None
    after_something = not m.time and not m.later and has(text, ("after", "baad"))  # "after my exam"
    if about_call and (other_time or after_something or m.time and has(text, UNTIL)):
        m.time = None
        m.unclear = True
        return
    m.wants_call = bool(m.time) or has(text, CALL)
    if m.wants_call and len(parents) == 1:
        m.speak_to = parents[0]
    m.unclear = len(parents) > 1
    if m.later and not m.time:
        m.wants_call = False  # not now, so first we ask for a good time


def no_call_before(text, now):
    """When may we call, after "don't call me today" or "don't call till Monday"? None if we cannot tell."""
    until, today = has(text, UNTIL), has(text, ("today", "aaj"))
    if until or has(text, ("now", "abhi")):  # "till 5 pm", or "not now, call at 5"
        time = find_time(text, now, "")
        if time and time != CLOSED and time > now:
            return time
    day = find_day(text, now)
    if day is None or today and find_day(re.sub(" (today|aaj) ", " ", text), now) is not None:  # two days: a person reads it
        return None
    time = next_open((now + timedelta(days=day if until else day + 1)).replace(hour=0, minute=0, second=0))
    return time if time > now else None


def find_class(text, asked):
    if has(text, ("dropper", "12th pass", "12th passed", "passed 12th", "12 pass", "12 passed")):
        return "12 passed"
    found = CLASS.search(text)
    if not found and asked == "class" and not re.search(r"\d ?(am|pm|baje) ", text):
        found = re.fullmatch(r"\D{0,10}(\d+)\D{0,10}", text)  # just "11", or "11 mein"
    if not found:
        return ""
    value = next(group for group in found.groups() if group)
    value = ROMAN.get(value, value)
    return value if value in ("6", "7", "8", "9", "10", "11", "12") else ""


def find_time(text, now, asked):
    """The moment to call, CLOSED if nobody works then, or None if no time was given."""
    text = re.sub(r" (\d\d?)(?: am| pm| baje)? (?:to|and|se) \d\d?(?= (?:am|pm|baje))", r" \1", text)  # "4 to 6 pm" is from 4
    clock = None
    for number in CLOCK.finditer(text):
        if number[1] or number[4] or asked == "time":  # "at 5" or "5 pm". A bare "5" only if we asked for a time
            clock = number
            break
    day = find_day(text, now)
    if has(text, NIGHT):
        return CLOSED
    if clock:
        hour, minute = int(clock[2]), int(clock[3] or 0)
        if hour > 23 or minute > 59:
            return CLOSED
        if clock[4] == "am":
            hour = hour % 12       # 12 am is midnight
        elif clock[4] == "pm":
            hour = hour % 12 + 12  # 12 pm is noon
        elif hour < 8 and not has(text, MORNING):
            hour += 12  # "5 baje" is 5 pm
    else:
        minute = 0
        if has(text, MORNING):
            hour = 10
        elif has(text, AFTERNOON):
            hour = 13
        elif has(text, EVENING):
            hour = 17
        elif asked == "time" and has(text, ("any time", "anytime", "kabhi bhi", "now", "abhi")):
            return next_open(now)
        elif day is None:
            return None
        elif day == 0 and is_open(now):
            return now  # "call me today"
        else:
            hour = OPENS

    time = (now + timedelta(days=day or 0)).replace(hour=hour, minute=minute, second=0)
    if time <= now:
        if day is not None:
            return CLOSED  # "today at 11", said at noon: ask again
        if clock and has(text, ("after", "ke baad")) and is_open(now):
            return now  # "after 11 am", said at noon
        time += timedelta(days=1)
    if day is None and time.weekday() == 6:  # "after 6 pm" on a Sunday means Monday
        time += timedelta(days=1)
    return time if is_open(time) else CLOSED


def find_day(text, now):
    """Days from today, or None if they did not name a day."""
    if has(text, ("day after tomorrow", "parso")):
        return 2
    if has(text, ("tomorrow", "kal")):
        return 1
    if has(text, ("today", "aaj")):
        return 0
    for number, name in enumerate(DAYS):
        if has(text, (name,)):
            return (number - now.weekday()) % 7
    return None


# ---------- does the course suit the class? ----------

# My assumption: two-year courses start in Class 11, one-year courses are for Class 12 or after.
SUITS = {"foundation": ("6", "7", "8", "9", "10"), "two-year": ("10", "11"), "one-year": ("12", "12 passed")}


def course_doubt(student_class, course):
    """True if a counsellor should check the course before advising."""
    return any(kind in course and student_class and student_class not in classes for kind, classes in SUITS.items())
