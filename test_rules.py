"""The clock, phone numbers, and what a message says. Run everything with:  python -m unittest"""
import json
import unittest
from datetime import datetime

from desk import HERE
from rules import (CLOSED, clean_phone, course_doubt, is_open, is_quiet, next_allowed, next_open, read_message,
                   student_key, working_days_between)

ANSWERS = json.loads((HERE / "answers.json").read_text(encoding="utf-8"))
FRIDAY_NOON = datetime(2026, 11, 27, 12)


def read(text, asked="", now=FRIDAY_NOON):
    return read_message(text, ANSWERS, now, asked)


class Clock(unittest.TestCase):
    def test_quiet_hours_are_9pm_to_8am(self):
        for hour, minute, quiet in ((20, 59, False), (21, 0, True), (0, 0, True), (7, 59, True), (8, 0, False)):
            self.assertEqual(is_quiet(datetime(2026, 11, 27, hour, minute)), quiet, (hour, minute))

    def test_a_night_message_waits_for_the_next_8am(self):
        self.assertEqual(next_allowed(datetime(2026, 11, 27, 22, 30, 5)), datetime(2026, 11, 28, 8))
        self.assertEqual(next_allowed(datetime(2026, 11, 28, 2, 15)), datetime(2026, 11, 28, 8))
        self.assertEqual(next_allowed(FRIDAY_NOON), FRIDAY_NOON)

    def test_counsellors_work_10_to_7_monday_to_saturday(self):
        for day, hour, minute, working in ((28, 10, 0, True), (28, 18, 59, True), (28, 9, 59, False), (28, 19, 0, False), (29, 12, 0, False)):
            self.assertEqual(is_open(datetime(2026, 11, day, hour, minute)), working, (day, hour, minute))
        monday = datetime(2026, 11, 30, 10)
        self.assertEqual(next_open(datetime(2026, 11, 28, 20, 5, 5)), monday)  # Saturday evening
        self.assertEqual(next_open(datetime(2026, 11, 29, 7)), monday)         # Sunday morning
        self.assertEqual(next_open(datetime(2026, 11, 27, 7)), datetime(2026, 11, 27, 10))
        self.assertEqual(next_open(FRIDAY_NOON), FRIDAY_NOON)

    def test_sunday_is_not_a_working_day(self):
        self.assertEqual(working_days_between(datetime(2026, 11, 28, 12), datetime(2026, 12, 1, 9)), 2)


class WhoIsThis(unittest.TestCase):
    def test_one_number_typed_in_many_ways(self):
        for typed in ("0000012345", "00000 12345", "+91 00000-12345", "91 0000012345", "00000012345", "(00000) 12345"):
            self.assertEqual(clean_phone(typed), "0000012345", typed)

    def test_impossible_numbers_are_refused(self):
        for typed in ("", "12345", "00000 1234O", "call me", "910000012345678", "11111111111", "120000012345"):
            with self.assertRaises(ValueError, msg=typed):
                clean_phone(typed)

    def test_a_student_is_a_phone_and_a_first_name(self):
        self.assertEqual(student_key("00000 12345", " dhruv  iyer"), student_key("+91 0000012345", "Dhruv"))
        self.assertNotEqual(student_key("0000012345", "Dhruv Iyer"), student_key("0000012345", "Neel Iyer"))
        with self.assertRaises(ValueError):
            student_key("0000012345", "  ")


class WhatAMessageSays(unittest.TestCase):
    def test_danger(self):
        for text in ("I want to die", "sucide karne ka mann hai", "I feel like dying", "main jee nahi paunga", "no point in living",
                     "I failed again, feeling hopeless", "stop, I want to kill myself", "आत्महत्या",
                     "मुझे मरना है", "जीना नहीं चाहता"):
            self.assertTrue(read(text).danger, text)
            self.assertEqual(read(text).ending, "", text)
        self.assertFalse(read("fees kitni hai").danger)

    def test_endings(self):
        for text, reason in (("STOP", "Asked us to stop"), ("Stop!!", "Asked us to stop"), ("message mat karo", "Asked us to stop"),
                             ("please don't message me", "Asked us to stop"), ("don't call or text me", "Asked us to stop"),
                             ("stop calling and messaging me", "Asked us to stop"), ("delete my number", "Asked us to stop"),
                             ("I did not fill any form", "Did not enquire"), ("wrong number", "Did not enquire"),
                             ("I joined another institute", "Joined another institute"),
                             ("dusri coaching mein admission le liya", "Joined another institute"), ("not interested", "Not interested")):
            m = read(text)
            self.assertEqual(m.ending, reason, text)
            self.assertFalse(m.no_call or m.unclear, text)

    def test_an_ordinary_message_never_ends_the_conversation(self):
        for text in ("which bus stop is nearest?", "hostel ka gate kab band karte ho", "I am not interested in JEE, I want NEET",
                     "my friend joined another institute", "I left allen, want to join you", "papa ko message mat karna",
                     "by mistake I filled class 10", "mujhe call mat karo"):
            self.assertEqual(read(text).ending, "", text)

    def test_do_not_call(self):
        for text in ("Do not call, send details on WhatsApp", "don\u2019t call me", "mujhe call mat karo", "no calls please", "only WhatsApp",
                     "call karne ki zarurat nahi", "stop calling me", "कॉल मत करो", "call karna band karo", "donot call me", "dnt call me",
                     "stop call me", "call mt kro", "mujhe call nahi chahiye", "कॉल करना बंद करो"):
            m = read(text)
            self.assertTrue(m.no_call, text)
            self.assertFalse(m.wants_call or m.unclear, text)

    def test_a_no_that_is_hard_to_place_is_read_by_a_person_before_any_call(self):
        for text, ask_first in (("don't call my father", True), ("papa ko call mat karna", True), ("don't call at 5 pm", True),
                                ("don't call my father, WhatsApp only", True), ("don't call today or tomorrow", True),
                                ("fees? and don't call my father", True), ("fees? papa ko nahi mummy ko call karo", False),
                                ("call me before 5 pm", False), ("call ka koi fayda nahi", False), ("every day a call, please stop", False), ("I will call you myself", False),
                                ("call se pareshan ho gaya hu", False), ("ask my father or mother to call", False)):
            m = read(text)
            self.assertEqual((m.unclear, m.ask_first), (True, ask_first), text)
            self.assertFalse(m.no_call or m.wants_call and m.speak_to, text)

    def test_not_now_is_not_the_same_as_never(self):
        saturday, monday = datetime(2026, 11, 28, 10), datetime(2026, 11, 30, 10)
        for text, time in (("please do not call me today", saturday), ("aaj call mat karna", saturday), ("call me, but not today", saturday),
                           ("please do not call till Monday", monday), ("monday se pehle call mat karna", monday),
                           ("don't call till Sunday", monday), ("don't call me tomorrow", monday),
                           ("5 baje se pehle call mat karna", datetime(2026, 11, 27, 17)), ("not now, call at 5", datetime(2026, 11, 27, 17)),
                           ("don't call me now", None), ("abhi call mat karo", None), ("I can't talk now", None)):
            m = read(text)
            self.assertEqual((m.time, m.later), (time, time is None), text)  # with no time, we ask for one
            self.assertFalse(m.no_call or m.wants_call or m.unclear, text)
        for text in ("do not call me today, WhatsApp only", "stop calling me now"):
            self.assertTrue(read(text).no_call, text)
        self.assertEqual(read("I got no call till now").topics, ["waiting for a call"])  # a complaint, not a wish

    def test_whom_to_call(self):
        for text, who in (("Call my father, not me", "father"), ("don't call me, call my father", "father"), ("mummy se baat karo", "mother"),
                          ("mere parents ko 5 baje call karo", "parents"), ("please call me", "")):
            m = read(text)
            self.assertTrue(m.wants_call, text)
            self.assertEqual(m.speak_to, who, text)
        self.assertTrue(read("my father is a farmer").unclear)
        self.assertFalse(read("kal call aaya tha, fees?").wants_call)  # about an old call

    def test_when_to_call(self):
        def day(number, hour, minute=0):
            return datetime(2026, 11, number, hour, minute)
        for text, expected in (
                ("Please call after 6 pm", day(27, 18)), ("6 baje ke baad", day(27, 18)), ("6 ke baad call karna", day(27, 18)),
                ("don't call before 5 pm", day(27, 17)), ("call me at 2.30 pm", day(27, 14, 30)), ("1 baje call karo", day(27, 13)),
                ("call between 4 and 6 pm", day(27, 16)), ("4 to 6 pm call karna", day(27, 16)), ("call me 4-6 pm", day(27, 16)), ("shaam ko call karo", day(27, 17)), ("dopahar mein call karna", day(27, 13)),
                ("kal subah 11 baje", day(28, 11)), ("call me tomorrow", day(28, 10)), ("subah call karna", day(28, 10)), ("call me monday at 10:30", day(30, 10, 30)),
                ("call after 11 am", FRIDAY_NOON), ("call me at 11 am", day(28, 11)), ("call at 12 pm tomorrow", day(28, 12)),
                ("today at 11 am please call", CLOSED), ("call me after 8 pm", CLOSED), ("7 baje call karo", CLOSED), ("subah 7 baje", CLOSED), ("subah 5 baje", CLOSED), ("call me today", FRIDAY_NOON),
                ("raat 10 baje call karo", CLOSED), ("raat 12 baje call karo", CLOSED), ("call me tonight", CLOSED), ("call me at 12 am", CLOSED), ("call me on sunday", CLOSED), ("parso call karo", CLOSED),
                ("call me at 24:00", CLOSED), ("call at 3:60 pm", CLOSED), ("good morning, please call me", None), ("after 12th", None), ("call me, I have 2 questions", None), ("is there a batch at 6 pm?", None),
                ("call me on 0000012345", None), ("2 din se wait kar raha hu", None), ("call after 2 days", None)):
            self.assertEqual(read(text).time, expected, text)
        self.assertTrue(read("don't call before 5 pm").wants_call)

    def test_a_date_it_does_not_work_out_goes_to_a_person(self):
        for text in ("call me on 2 dec at 4 pm", "30 november ko 3 baje call karo", "call me after 2 days", "call me in 1 hour",
                     "call me next week", "call me after my exam", "call me 28/11 at 4 pm", "call me on 28/11", "call me on 3.12 at 4 pm",
                     "28-11 at 4 pm call me", "call me on 28-11-2026", "29.11.26 4pm call me", "call me 28/11/2026 at 4 pm", "call me at half past four", "पापा को शाम 6 बजे के बाद कॉल करना"):
            m = read(text)
            self.assertEqual((m.time, m.wants_call, m.unclear), (None, False, True), text)

    def test_after_6_pm_when_we_are_closed_means_the_next_working_day(self):
        for now in (datetime(2026, 11, 28, 19, 30), datetime(2026, 11, 29, 12)):  # Saturday evening, Sunday
            self.assertEqual(read("Please call after 6 pm", now=now).time, datetime(2026, 11, 30, 18), now)

    def test_a_bare_number_is_read_by_what_we_asked(self):
        self.assertEqual(read("11", asked="class").student_class, "11")
        self.assertEqual(read("5", asked="time").time, datetime(2026, 11, 27, 17))
        self.assertEqual(read("any time", asked="time").time, FRIDAY_NOON)
        self.assertIsNone(read("class 11", asked="time").time)
        self.assertEqual(read("11 baje", asked="class").student_class, "")
        self.assertTrue(read("11").unclear)

    def test_class(self):
        for text, expected in (("class 11", "11"), ("I am in 12th", "12"), ("Class XI student", "11"), ("dropper hoon", "12 passed"),
                               ("12th pass", "12 passed"), ("class 25", ""), ("call me after 6 pm", "")):
            self.assertEqual(read(text).student_class, expected, text)

    def test_questions_in_english_and_hinglish(self):
        for text, topic in (("Fees kitni hai?", "fees"), ("kitna paisa lagega", "fees"), ("फीस कितनी है", "fees"), ("any scholarship?", "discounts"),
                            ("Is hostel available?", "hostel facilities"), ("demo class milega kya", "demo classes"),
                            ("weekend classes?", "class timings"), ("where is your centre?", "address and directions"), ("online classes hai?", "online classes"),
                            ("I need a parking space.", "centre facilities"), ("Is the centre wheelchair accessible?", "centre facilities"),
                            ("Can I bring my laptop?", "centre facilities"), ("is there a test series", "books and tests"),
                            ("Which batch is starting next?", "batch dates"), ("which course is best", "choosing a course"),
                            ("selection guarantee?", "guarantee"), ("can I pay by UPI?", "payment"), ("are you a robot?", "who is this"),
                            ("nobody called me", "waiting for a call"), ("aap log call kyu nahi karte", "waiting for a call")):
            m = read(text)
            self.assertIn(topic, m.topics, text)
            self.assertFalse(m.no_call or m.unclear, text)

    def test_what_it_does_not_know_is_marked_unclear(self):
        for text in ("swimming pool hai kya", "asdfgh", "I wish I was never born", "bahut tension hai", "fees ka tension hai", "class 12 mein fail ho gaya",
                     "class 12 hu, kya admission milega"):
            self.assertTrue(read(text).unclear, text)
        for text in ("ok thanks", "\U0001F44D", "class 11", "hostel?", "please call me", "busy hu", "no calls please"):
            self.assertFalse(read(text).unclear, text)

    def test_language(self):
        self.assertTrue(read("hostel hai kya").hindi)
        self.assertTrue(read("फीस").hindi)
        self.assertFalse(read("Is there a hostel for girls?").hindi)


class CourseFit(unittest.TestCase):
    def test_only_a_mismatch_is_flagged(self):
        for student_class, course, doubt in (("10", "NEET one-year", True), ("12", "JEE two-year", True), ("12", "Class 10 foundation", True),
                                             ("11", "JEE two-year", False), ("12 passed", "NEET one-year", False), ("", "JEE two-year", False)):
            self.assertEqual(course_doubt(student_class, course), doubt, (student_class, course))


if __name__ == "__main__":
    unittest.main()
