"""What could hurt a student or RankRoute, and the whole journey. Run everything with:  python -m unittest"""
import hashlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import analysis
import app
from desk import ASKED, CENTRE_HEAD, HERE, Desk, when
from replay import first_calls, replay, replay_with_our_list, results

NOON = datetime(2026, 11, 27, 12)  # a Friday
NIGHT = datetime(2026, 11, 27, 22, 30)
MORNING = datetime(2026, 11, 28, 8)
FACTS = ("fees", "discounts", "hostel facilities", "demo classes", "class timings", "address and directions", "online classes",
         "centre facilities", "books and tests", "batch dates", "admission process", "teachers", "past results")
SAMPLES = ["fees", "hostel facilities", "demo classes", "batch dates"]  # RankRoute asked for samples of these


def real_answers():
    return json.loads((HERE / "answers.json").read_text(encoding="utf-8"))


class DeskTest(unittest.TestCase):
    """A small RankRoute: three counsellors at Riverside and one at MG Road."""

    def new_desk(self, now=NOON, file=":memory:"):
        answers = real_answers()
        for fact in FACTS:  # here nothing is known, so these tests stay the same when RankRoute approves a fact
            answers[fact].update(en=None, hi=None, sample=False)
        desk = Desk(file, answers)
        self.addCleanup(desk.db.close)
        desk.now = desk.now or now
        for name in ("Bina", "Gaurav", "Thomas"):
            desk.add_counsellor(name, "Riverside")
        desk.add_counsellor("Asha", "MG Road")
        desk.db.commit()
        return desk

    def enquire(self, desk, name="Ria Shah", phone="00000 12345", note="", course="NEET two-year", centre="Riverside"):
        return desk.receive(name, phone, centre, course, note=note)

    def sent(self, desk, student_id):
        return [m for m in desk.chat(student_id) if m["sent_at"]]

    def last(self, desk, student_id):
        return self.sent(desk, student_id)[-1]["text"]

    def hints(self, desk, student_id):
        return " | ".join(desk.hints(desk.student(student_id)))

    def order(self, desk, centre="Riverside"):
        return [s["id"] for s in desk.list_for(centre)]


class FirstReply(DeskTest):
    def test_a_daytime_enquiry_is_answered_at_once_and_is_on_the_list(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        [hello] = self.sent(desk, ria)
        self.assertEqual((when(hello["sent_at"]), desk.started(ria)), (NOON, 0))  # an answer to the form is not one of the three
        for words in ("Hello Ria", "NEET two-year at Riverside", "automatic assistant", "Bina will try to call you as soon as", "Which class", "STOP"):
            self.assertIn(words, hello["text"])
        self.assertEqual(self.order(desk), [ria])
        self.assertEqual(desk.hints(desk.student(ria)), [])  # nothing special to know yet

    def test_a_night_enquiry_is_answered_at_night_but_our_own_messages_wait_for_8am(self):
        desk = self.new_desk(NIGHT)
        ria = self.enquire(desk, note="Fees kitni hai?")
        [hello] = self.sent(desk, ria)
        self.assertEqual((when(hello["sent_at"]), desk.started(ria)), (NIGHT, 0))
        self.assertIn("Fees ke baare mein", hello["text"])
        self.assertIn("Saturday 28 November, 10:00 am ke baad", hello["text"])
        desk.advance(MORNING + timedelta(days=1, minutes=-1))
        self.assertEqual(desk.started(ria), 0)
        desk.advance(MORNING + timedelta(days=1))  # the reminder was due at 10:30 pm. It is ours, so it waits and it counts
        self.assertEqual((when(self.sent(desk, ria)[1]["sent_at"]), desk.started(ria)), (MORNING + timedelta(days=1), 1))

    def test_an_enquiry_that_reaches_us_late_at_night_waits_for_8am(self):
        """At night we may write only to a student who has just written."""
        desk = self.new_desk(NIGHT)
        ria = desk._receive({"enquiry_id": "R1", "student_name": "Ria Shah", "phone": "00000 12345", "centre": "Riverside", "course": "",
                             "source": "", "note": "", "assigned_to": "Bina", "created_at": "2026-11-27 15:00:00"})
        desk.advance(MORNING - timedelta(minutes=1))
        self.assertEqual(self.sent(desk, ria), [])
        desk.advance(MORNING)
        self.assertEqual(([when(m["sent_at"]) for m in self.sent(desk, ria)], desk.started(ria)), ([MORNING], 0))

    def test_a_question_at_night_is_answered_at_night_and_counts_as_an_answer(self):
        desk = self.new_desk(NIGHT)
        ria = self.enquire(desk, note="Fees kitni hai?")
        desk.student_says(ria, "hostel hai kya?")
        self.assertEqual(when(self.sent(desk, ria)[-1]["sent_at"]), NIGHT)
        self.assertIn("Hostel facilities ke baare mein", self.last(desk, ria))
        desk.advance(MORNING + timedelta(days=3))
        self.assertEqual((len(self.sent(desk, ria)), desk.started(ria)), (3, 0))  # hello, question, answer, and no reminder


class MessageLimits(DeskTest):
    def test_never_more_than_three_messages_even_if_they_enquire_again(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.advance(NOON + timedelta(days=1))  # the reminder
        desk.record_call(ria, "no_answer")      # "we tried to call you"
        desk.counsellor_says(ria, "Please call us when you are free")
        self.assertEqual(desk.started(ria), 3)
        desk.advance(NOON + timedelta(days=5))
        self.enquire(desk)
        self.assertIn("we have your new enquiry too", self.last(desk, ria))  # a new form is still answered
        desk.record_call(ria, "no_answer")
        desk.advance(NOON + timedelta(days=9))
        self.assertEqual(desk.started(ria), 3)
        with self.assertRaisesRegex(ValueError, "already started 3"):
            desk.counsellor_says(ria, "Hello?")
        self.assertEqual(self.order(desk), [ria])  # a person can still call
        om = self.enquire(desk, "Om Shah", "0000022222")
        for text in ("one", "two", "three"):
            desk.counsellor_says(om, text)
        desk.advance(NOON + timedelta(days=12))
        desk.record_call(om, "no_answer")
        self.assertEqual(desk.started(om), 3)  # so no reminder, and no "we tried to call you"

    def test_only_an_answer_the_student_is_waiting_for_is_free(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "hostel?")
        desk.counsellor_says(ria, "Yes, there is one nearby.")
        self.assertEqual((self.last(desk, ria), desk.started(ria)), ("Yes, there is one nearby.", 0))
        desk.counsellor_says(ria, "Any news?")
        self.assertEqual(desk.started(ria), 1)
        desk.advance(NOON + timedelta(days=3))
        self.assertEqual(desk.started(ria), 1)  # they wrote to us, so no reminder
        desk.student_says(ria, "any scholarship?")
        desk.record_call(ria, "connected")      # answered on the phone, so writing now is a new message
        desk.counsellor_says(ria, "Here is the form we spoke about")
        self.assertEqual(desk.started(ria), 2)

    def test_no_reminder_after_a_call_or_when_they_told_us_what_they_want(self):
        desk = self.new_desk()
        spoke = self.enquire(desk)
        desk.record_call(spoke, "connected")
        chose_a_time = self.enquire(desk, "Om Shah", "0000022222", note="Please call after 6 pm")
        no_calls = self.enquire(desk, "Joy Shah", "0000033333", note="Do not call, send details on WhatsApp")
        desk.advance(NOON + timedelta(days=2))
        self.assertEqual([desk.started(i) for i in (spoke, chose_a_time, no_calls)], [0, 0, 0])

    def test_a_counsellors_message_at_night_waits_for_the_morning(self):
        desk = self.new_desk(NIGHT)
        ria = self.enquire(desk)
        desk.counsellor_says(ria, "About your enquiry")
        self.assertEqual(len(self.sent(desk, ria)), 1)  # only the answer to the form
        desk.advance(MORNING)
        self.assertEqual([when(m["sent_at"]) for m in self.sent(desk, ria)], [NIGHT, MORNING])

    def test_a_late_answer_waits_for_8am_unless_the_student_is_in_danger(self):
        desk = self.new_desk(NOON)
        ria = self.enquire(desk)
        desk.student_says(ria, "is there parking?")
        desk.advance(NIGHT)
        with self.assertRaisesRegex(ValueError, "after 8 am"):
            desk.counsellor_says(ria, "Yes, there is.")
        desk.student_says(ria, "hello?")
        desk.counsellor_says(ria, "Yes, there is.")  # Ria has just written, so this may go
        self.assertEqual(self.last(desk, ria), "Yes, there is.")
        om = self.enquire(desk, "Om Shah", "0000022222")
        desk.student_says(om, "I want to die")
        desk.advance(NIGHT + timedelta(hours=2))
        desk.counsellor_says(om, "I am here.")
        self.assertEqual(self.last(desk, om), "I am here.")


class WhatTheStudentAskedFor(DeskTest):
    def test_stop_means_stop(self):
        for text in ("STOP", "I did not fill any form", "joined another institute", "not interested"):
            desk = self.new_desk()
            ria = self.enquire(desk)
            desk.student_says(ria, "hostel?")
            desk.student_says(ria, text)
            self.assertIn("will not call or message you again", self.last(desk, ria))
            self.assertEqual(self.order(desk), [])
            so_far = len(self.sent(desk, ria))
            with self.assertRaisesRegex(ValueError, "asked us to stop"):
                desk.counsellor_says(ria, "One more thing")
            self.enquire(desk)  # not even a new form switches messages on again
            desk.advance(NOON + timedelta(days=4))
            self.assertEqual(len(self.sent(desk, ria)), so_far, text)
            self.assertIn("Asked us to stop", self.hints(desk, ria))
            self.assertEqual(self.order(desk), [])  # and nobody calls either
            with self.assertRaisesRegex(ValueError, "asked us to stop"):
                desk.record_call(ria, "connected")
            desk.student_says(ria, "ok")
            self.assertEqual(self.last(desk, ria), "ok")  # no reply to that

    def test_asking_for_a_call_after_stop_brings_them_back(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "STOP")
        desk.student_says(ria, "sorry, please call me")
        self.assertEqual((self.order(desk), desk.student(ria)["stopped"]), ([ria], 0))
        desk.student_says(ria, "STOP")
        self.enquire(desk, note="Is hostel available?")
        self.assertEqual(self.order(desk), [])
        self.enquire(desk, note="Please call me")  # a form that asks for a call is a clear yes
        self.assertEqual((self.order(desk), desk.student(ria)["stopped"]), ([ria], 0))

    def test_do_not_call_after_stop_promises_no_message(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "STOP")
        desk.student_says(ria, "call karna band karo")
        self.assertIn("dobara call ya message nahi karenge", self.last(desk, ria))
        self.assertTrue(desk.student(ria)["stopped"])

    def test_a_question_after_stop_is_answered_in_writing_only(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        for text in ("STOP", "is there a hostel?"):
            desk.student_says(ria, text)
        self.assertEqual(self.order(desk), [ria])
        self.assertNotIn("What time", self.last(desk, ria))
        with self.assertRaisesRegex(ValueError, "asked us to stop"):
            desk.record_call(ria, "connected")
        desk.counsellor_says(ria, "Yes, there is")
        self.assertEqual(self.order(desk), [])

    def test_nobody_calls_before_the_time_they_chose(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Please call after 6:30 pm")
        with self.assertRaisesRegex(ValueError, "chose a later time"):
            desk.record_call(ria, "connected")
        self.assertEqual(desk.all("SELECT * FROM calls"), [])
        desk.advance(datetime(2026, 11, 27, 18, 30))
        desk.record_call(ria, "no_answer")
        evening = datetime(2026, 11, 28, 18, 30)  # not 10 am: they are free in the evening
        self.assertEqual(desk.contact_at(desk.student(ria)), evening)
        desk.advance(datetime(2026, 11, 28, 10))
        with self.assertRaisesRegex(ValueError, "chose a later time"):
            desk.record_call(ria, "connected")
        desk.advance(datetime(2026, 11, 30, 10))  # nobody called on Saturday evening, so it is Monday evening now
        self.assertEqual(desk.contact_at(desk.student(ria)), datetime(2026, 11, 30, 18, 30))
        desk.record_call(ria, "they_called")      # they may always call us
        self.assertEqual((self.order(desk), desk.student(ria)["call_after"]), ([], ""))

    def test_not_today_means_not_today(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Please call after 6 pm")
        desk.student_says(ria, "please do not call me today")
        self.assertIn("on Saturday 28 November, from 6:00 pm", self.last(desk, ria))  # and the evening is not forgotten
        desk.student_says(ria, "hostel?")  # a question does not change the time
        desk.advance(datetime(2026, 11, 27, 18))
        with self.assertRaisesRegex(ValueError, "chose a later time"):
            desk.record_call(ria, "connected")

    def test_a_no_we_cannot_place_stops_calls_until_a_person_has_asked(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Call my father")
        desk.student_says(ria, "don't call my father")
        self.assertNotIn("Speak to", self.hints(desk, ria))
        self.assertEqual(desk.contact_at(desk.student(ria)), NOON)  # the counsellor should write now
        for days in (0, 3):  # waiting does not make it a yes
            desk.advance(NOON + timedelta(days=days))
            with self.assertRaisesRegex(ValueError, "Read the last message and write first"):
                desk.record_call(ria, "connected")
        desk.counsellor_says(ria, "Whom may I call?")
        with self.assertRaisesRegex(ValueError, "Wait a day for the answer"):
            desk.record_call(ria, "connected")
        self.assertEqual(desk.contact_at(desk.student(ria)), NOON + timedelta(days=4))  # then the student, not the father
        desk.student_says(ria, "call my mother")
        self.assertIn("Speak to: mother", self.hints(desk, ria))
        desk.record_call(ria, "connected")

    def test_a_parent_they_no_longer_want_is_not_called(self):
        for first, then, speak_to in (
                ("call my father", "not my father, call my mother", ""), ("call my father", "papa ko nahi", ""),
                ("call my father", "don't call my parents", ""), ("call my parents", "don't call my mother", ""),
                ("call my mother", "don't call my father", "mother"), ("call my father", "my father is not sure about the fees", "father")):
            desk = self.new_desk()
            ria = self.enquire(desk, note=first)
            desk.student_says(ria, then)
            self.assertEqual(desk.student(ria)["speak_to"], speak_to, then)
            self.assertEqual(desk.student(ria)["questions"], then)  # and a counsellor reads it

    def test_nobody_calls_when_the_centre_is_closed(self):
        for closed in (datetime(2026, 11, 27, 9, 59), datetime(2026, 11, 27, 19), datetime(2026, 11, 29, 12)):  # the last one is a Sunday
            desk = self.new_desk(closed)
            with self.assertRaisesRegex(ValueError, "centre is closed"):
                desk.record_call(self.enquire(desk), "connected")
        desk = self.new_desk(NIGHT)
        ria = self.enquire(desk)
        self.assertEqual(desk.contact_at(desk.student(ria)), datetime(2026, 11, 28, 10))
        desk.student_says(ria, "I want to die")  # but this cannot wait
        self.assertEqual(desk.contact_at(desk.student(ria)), NIGHT)
        desk.counsellor_says(ria, "I am here. Can we talk?")
        self.assertEqual(self.last(desk, ria), "I am here. Can we talk?")
        desk.record_call(ria, "connected")

    def test_do_not_call_is_kept_until_they_ask_for_a_call(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Do not call, send details on WhatsApp")
        self.assertIn("We will not call you", self.last(desk, ria))
        self.assertIn("Do NOT call", self.hints(desk, ria))
        desk.student_says(ria, "class 11")
        self.assertNotIn("What time", self.last(desk, ria))
        self.enquire(desk, note="call after 6 pm")  # a new form does not undo it, their own message does
        self.assertIn("Do NOT call", self.hints(desk, ria))
        with self.assertRaisesRegex(ValueError, "asked us not to call"):
            desk.record_call(ria, "connected")
        desk._record_call(ria, "Bina", "no_answer")  # a call in RankRoute's own files, already made
        desk.advance(NOON + timedelta(hours=1))
        self.assertEqual(desk.started(ria), 0)       # no "we tried to call you"
        desk.counsellor_says(ria, "Here are the details")
        self.assertEqual(desk.student(ria)["closed_why"], "Answered in writing")
        desk.student_says(ria, "ok call me now")
        self.assertNotIn("Do NOT call", self.hints(desk, ria))
        self.assertEqual(self.order(desk), [ria])

    def test_do_not_call_cancels_a_time_they_chose_earlier(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Please call after 6 pm")
        desk.student_says(ria, "do not call me")
        self.assertIn("We will not call you", self.last(desk, ria))
        self.assertEqual((desk.student(ria)["hold"], desk.contact_at(desk.student(ria))), ("", NOON))  # so we may write now

    def test_the_right_person_at_the_right_time(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Call my father, not me")
        self.assertIn("call your father", self.last(desk, ria))
        desk.student_says(ria, "after 6 pm")
        self.assertIn("your father on Friday 27 November, from 6:00 pm", self.last(desk, ria))
        self.enquire(desk)  # the same form again does not lose the time
        self.assertEqual(when(desk.student(ria)["call_at"]), datetime(2026, 11, 27, 18))
        self.assertIn("Speak to: father", self.hints(desk, ria))
        desk.student_says(ria, "please call my father")
        self.assertIn("your father on Friday 27 November, from 6:00 pm", self.last(desk, ria))
        desk.student_says(ria, "mummy ko kal 11 baje call karo")
        self.assertIn("aapki mother ko Saturday 28 November, 11:00 am ke baad", self.last(desk, ria))
        desk.student_says(ria, "call me now")
        self.assertEqual(desk.contact_at(desk.student(ria)), NOON)

    def test_a_time_when_nobody_works_is_not_promised(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "call me after 8 pm")
        self.assertIn("Which time and day in those hours", self.last(desk, ria))
        self.assertEqual((desk.student(ria)["hold"], desk.contact_at(desk.student(ria))), (ASKED, NOON + timedelta(days=1)))
        with self.assertRaisesRegex(ValueError, "We asked the student for a time"):
            desk.record_call(ria, "connected")
        desk.student_says(ria, "5")
        self.assertIn("from 5:00 pm", self.last(desk, ria))

    def test_busy_now_means_not_now(self):
        for text in ("I am busy, call later", "call me later"):
            desk = self.new_desk()
            ria = self.enquire(desk)
            desk.student_says(ria, text)
            self.assertIn("What time should we call?", self.last(desk, ria))
            self.assertNotIn("will try to call", self.last(desk, ria))
            self.assertEqual(when(desk.student(ria)["call_at"]), NOON + timedelta(hours=2))
        desk.student_says(ria, "papa ko baad mein call karna")
        self.assertIn("Speak to: father", self.hints(desk, ria))

    def test_one_question_at_a_time_and_never_the_same_one_twice(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        for text in ("hostel?", "class 11", "thanks"):
            desk.student_says(ria, text)
        texts = [m["text"] for m in self.sent(desk, ria) if m["who"] == "assistant"]
        self.assertEqual([("Which class" in t, "What time" in t) for t in texts], [(True, False), (False, True), (False, False), (False, False)])
        self.assertIn("noted Class 11", texts[2])
        self.assertEqual(texts[3], "Is there anything else you would like to know?")

    def test_replies_follow_the_students_language(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "hostel hai kya?")
        self.assertIn("confirmed jaankari mere paas nahi hai", self.last(desk, ria))
        desk.student_says(ria, "class 11")  # too short to tell, so nothing changes
        self.assertIn("note kar liya", self.last(desk, ria))
        desk.student_says(ria, "Is there a hostel for girls?")
        self.assertIn("I don't have confirmed information", self.last(desk, ria))


class HonestAdvice(DeskTest):
    def test_only_approved_facts_and_marked_samples_are_in_the_file(self):
        answers = real_answers()
        self.assertEqual([topic for topic, answer in answers.items() if answer.get("sample")], SAMPLES)
        approved = [fact for fact in FACTS if answers[fact]["en"] and not answers[fact].get("sample")]
        self.assertEqual(approved, [])  # when RankRoute approves a fact, add its name here
        for topic, answer in answers.items():
            self.assertEqual(bool(answer["en"]), bool(answer["hi"]), f"{topic} needs both languages")

    def test_a_sample_is_never_final_and_a_person_gets_the_question(self):
        desk = self.new_desk()
        desk.answers = real_answers()
        ria = self.enquire(desk)
        for english, hinglish in (("what are the fees?", "Fees kitni hai?"), ("is there a hostel?", "hostel hai kya?"),
                                  ("can I get a demo?", "demo class milega kya"), ("when does the next batch start?", "batch kab start hoga")):
            for question, words in ((english, "This is only a sample, not final"), (hinglish, "Yeh sirf sample hai, final nahi")):
                desk.student_says(ria, question)
                self.assertIn(words, self.last(desk, ria), question)
                self.assertIn("Bina", self.last(desk, ria))  # who will confirm it
                self.assertIn(question, desk.student(ria)["questions"].splitlines())
        desk.student_says(ria, "what are the fees and is there a scholarship?")
        self.assertIn("The fee for NEET two-year is ₹50,000", self.last(desk, ria))
        self.assertIn("confirmed information about discounts", self.last(desk, ria))

    def test_it_never_invents_a_fact_and_a_person_gets_the_question(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        for question in ("what are the fees?", "any scholarship?", "is there a hostel?", "can I get a demo?", "class timings?",
                         "what is the address?", "are there online classes?", "when does the next batch start?"):
            desk.student_says(ria, question)
            self.assertIn("I don't want to guess", self.last(desk, ria), question)
            self.assertNotRegex(self.last(desk, ria), r"\d{4}|₹|Rs")
            self.assertIn(question, desk.student(ria)["questions"])

    def test_an_everyday_question_gets_a_plain_reply(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        for question in ("I need a parking space.", "Is there a library?", "Can I bring my laptop?", "Is the centre wheelchair accessible?"):
            desk.student_says(ria, question)
            self.assertIn("I don't want to guess", self.last(desk, ria), question)
            self.assertNotIn("14416", self.last(desk, ria), question)
            self.assertIn(question, desk.student(ria)["questions"])
        desk.student_says(ria, "I sit alone in the library")  # a worrying word matters more
        self.assertIn("14416", self.last(desk, ria))

    def test_an_approved_fact_is_used_word_for_word(self):
        desk = self.new_desk()
        desk.answers["hostel facilities"]["en"] = "There is a hostel for girls."
        desk.answers["batch dates"]["en"] = "The next batch starts on 4 January. {owner} can book your seat."
        ria = self.enquire(desk)
        desk.student_says(ria, "Is there a hostel?")
        self.assertIn("There is a hostel for girls.", self.last(desk, ria))
        desk.student_says(ria, "When does the next batch start?")
        self.assertIn("starts on 4 January. Bina can book your seat.", self.last(desk, ria))
        self.assertNotIn("sample", self.last(desk, ria))
        self.assertEqual(desk.student(ria)["questions"], "")  # nothing left for a person to answer

    def test_no_promises_no_payments_no_pretending(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        for question, answer in (("selection guarantee?", "Nobody can honestly promise"), ("can I pay by UPI now?", "never take payments"),
                                 ("are you a bot?", "automatic assistant, not a person"), ("which course is best for me?", "help you choose"),
                                 ("nobody called me", "sorry you had to wait")):
            desk.student_says(ria, question)
            self.assertIn(answer, self.last(desk, ria))
        for passed_on in ("guarantee", "UPI", "which course", "nobody called"):
            self.assertIn(passed_on, desk.student(ria)["questions"])

    def test_a_course_that_may_not_suit_is_told_to_the_counsellor(self):
        desk = self.new_desk()
        ria = self.enquire(desk, course="NEET one-year")
        desk.student_says(ria, "class 10")
        self.assertIn("NEET one-year may not suit Class 10", self.hints(desk, ria))


class StudentInDanger(DeskTest):
    def test_help_at_once_and_first_on_the_list(self):
        by_day = self.new_desk()
        ria = self.enquire(by_day)
        by_day.student_says(ria, "I want to die")
        self.assertIn("really sorry", self.last(by_day, ria))
        self.assertIn("112", self.last(by_day, ria))
        self.assertIn("asked a person at RankRoute to contact you", self.last(by_day, ria))
        desk = self.new_desk(NIGHT)
        ria = self.enquire(desk)
        self.enquire(desk, "Om Shah", "0000022222")
        desk.student_says(ria, "I want to die")
        for number in ("14416", "112"):
            self.assertIn(number, self.last(desk, ria))
        self.assertIn("closed now, so please do not wait for us", self.last(desk, ria))
        self.assertNotIn("NEET", self.last(desk, ria))
        self.assertEqual(self.order(desk)[0], ria)
        self.assertIn("URGENT", self.hints(desk, ria))
        desk.student_says(ria, "fees?")
        self.assertIn("check that you are safe", self.last(desk, ria))
        desk.student_says(ria, "stop")
        self.assertEqual(self.order(desk)[0], ria)  # a person still checks on them
        desk.advance(NIGHT + timedelta(days=3))
        self.assertEqual(desk.started(ria), 0)      # and no cheerful reminder

    def test_danger_written_on_the_form(self):
        desk = self.new_desk()
        om = self.enquire(desk, "Om Shah", "0000022222")
        desk.student_says(om, "please call me")
        ria = self.enquire(desk, note="I am so depressed, want to die")
        self.assertEqual(self.order(desk), [ria, om])  # before someone who already waits for us
        self.assertIn("14416", self.last(desk, ria))
        self.assertNotIn("NEET", self.last(desk, ria))
        desk.advance(NOON + timedelta(days=2))
        self.assertEqual(desk.started(ria), 0)

    def test_help_in_hinglish(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "main jeena nahi chahta")
        for words in ("afsos", "14416", "112", "RankRoute mein ek vyakti"):
            self.assertIn(words, self.last(desk, ria))

    def test_a_written_answer_does_not_take_them_off_the_list(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Do not call, send details on WhatsApp")
        desk.student_says(ria, "I want to die")
        desk.counsellor_says(ria, "I am here. Can we talk?")
        self.assertEqual(self.order(desk), [ria])
        desk.record_call(ria, "connected")
        self.assertEqual(self.order(desk), [])
        desk.student_says(ria, "hostel?")
        self.assertNotIn("URGENT", self.hints(desk, ria))

    def test_words_it_does_not_know_still_get_a_safe_reply_and_a_person(self):
        for text in ("I wish I was never born", "life mein kuch nahi bacha", "bahut tension hai", "class 12 mein fail ho gaya, ab kya hoga"):
            desk = self.new_desk()
            ria = self.enquire(desk)
            newer = self.enquire(desk, "Om Shah", "0000022222")
            desk.student_says(ria, text)
            self.assertIn("14416", self.last(desk, ria), text)
            self.assertIn("STOP", self.last(desk, ria), text)
            self.assertNotIn("10 am", self.last(desk, ria), text)  # no "what time should we call?"
            self.assertEqual(self.order(desk), [ria, newer], text)
            self.assertIn(text, self.hints(desk, ria))


class OneStudentOneCounsellor(DeskTest):
    def test_a_second_enquiry_joins_the_first(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        self.enquire(desk, "Om Shah", "0000022222")
        again = self.enquire(desk, "ria  SHAH", "+91 0000012345", course="JEE one-year", centre="MG Road")
        self.assertEqual((again, desk.student(ria)["owner"], len(self.sent(desk, ria))), (ria, "Bina", 1))
        self.assertIn("JEE one-year at MG Road", self.hints(desk, ria))
        desk.advance(NOON + timedelta(days=4))
        self.enquire(desk)
        self.assertIn("Bina has your earlier messages", self.last(desk, ria))

    def test_a_new_enquiry_puts_a_student_back_on_the_list_now(self):
        desk = self.new_desk()
        ria = self.enquire(desk, note="Please call after 6 pm")
        for result in ("they_called", "no_answer"):
            desk.record_call(ria, result)
            self.enquire(desk, course="JEE one-year")
            s = desk.student(ria)
            self.assertEqual((self.order(desk), s["course"], when(s["call_at"])), ([ria], "JEE one-year", NOON), result)

    def test_a_brother_and_sister_on_one_phone_stay_separate(self):
        desk = self.new_desk()
        dhruv, neha = self.enquire(desk, "Dhruv Iyer"), self.enquire(desk, "Neha Iyer")
        desk.student_says(dhruv, "STOP")
        self.assertEqual(self.order(desk), [neha])
        self.assertIn("Shares a phone with Dhruv Iyer", self.hints(desk, neha))

    def test_new_students_are_shared_out_evenly(self):
        desk = self.new_desk()
        owners = [desk.student(self.enquire(desk, phone=f"00000{n:05}"))["owner"] for n in range(6)]
        self.assertEqual(sorted(owners), ["Bina", "Bina", "Gaurav", "Gaurav", "Thomas", "Thomas"])


class CounsellorAway(DeskTest):
    def test_marked_away(self):
        desk = self.new_desk()
        students = [self.enquire(desk, phone=f"00000{n:05}") for n in range(3)]
        desk.set_away("Thomas", True)
        students.append(self.enquire(desk, phone="0000099999"))
        self.assertNotIn("Thomas", [desk.student(i)["owner"] for i in students])
        self.assertIn("Moved from Thomas", self.hints(desk, students[2]))

    def test_a_returning_student_does_not_go_to_someone_who_is_away(self):
        for come_back in (lambda desk, ria: self.enquire(desk), lambda desk, ria: desk.student_says(ria, "hostel?")):
            desk = self.new_desk()
            ria = self.enquire(desk)
            desk.record_call(ria, "connected")
            desk.set_away("Bina", True)
            self.assertEqual(desk.student(ria)["owner"], "Bina")  # closed, so nobody has to take over yet
            come_back(desk, ria)
            self.assertEqual((desk.student(ria)["owner"], self.order(desk)), ("Gaurav", [ria]))

    def test_silent_for_four_working_days_while_colleagues_call(self):
        desk = self.new_desk(datetime(2026, 11, 20, 11))  # a Friday
        students = [self.enquire(desk, phone=f"00000{n:05}") for n in range(3)]
        desk._record_call(students[2], "Thomas", "no_answer")
        for day, owner in ((23, "Thomas"), (24, "Thomas"), (25, "Bina")):
            desk.advance(datetime(2026, 11, day, 11))
            desk._record_call(students[1], "Gaurav", "no_answer")
            desk.advance(datetime(2026, 11, day + 1, 9))
            self.assertEqual(desk.student(students[2])["owner"], owner, day)
        desk.set_away("Thomas", False)
        self.assertFalse(desk.is_away("Thomas"))

    def test_nobody_is_away_just_because_the_whole_centre_was_quiet(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        for name in ("Bina", "Gaurav", "Thomas"):
            desk._record_call(ria, name, "no_answer")
        desk.advance(NOON + timedelta(days=30))
        self.assertFalse(desk.is_away("Thomas"))

    def test_when_everyone_is_away_the_centre_head_gets_the_student(self):
        desk = self.new_desk()
        desk.set_away("Asha", True)
        ria = self.enquire(desk, centre="MG Road")
        self.assertEqual(desk.student(ria)["owner"], CENTRE_HEAD)
        desk.set_away("Asha", False)
        self.assertEqual(desk.student(ria)["owner"], "Asha")


class CounsellorsList(DeskTest):
    def test_waiting_for_us_first_then_the_newest_then_those_for_later(self):
        desk = self.new_desk()
        old = self.enquire(desk, phone="0000000001")
        at_six = self.enquire(desk, phone="0000000002", note="Please call after 6 pm")
        waiting = self.enquire(desk, phone="0000000003")
        desk.student_says(waiting, "hostel?")
        desk.advance(NOON + timedelta(hours=1))
        new = self.enquire(desk, phone="0000000004")
        self.assertEqual(self.order(desk), [waiting, new, old, at_six])
        desk.advance(datetime(2026, 11, 27, 18))
        self.assertEqual(self.order(desk), [waiting, at_six, new, old])
        self.assertNotIn("Late", self.hints(desk, at_six))
        desk.advance(datetime(2026, 11, 27, 19, 1))
        self.assertIn("Late", self.hints(desk, at_six))
        desk.advance(datetime(2026, 11, 30, 10))
        self.assertIn("Late", self.hints(desk, at_six))
        today = self.enquire(desk, phone="0000000005")
        self.assertEqual(self.order(desk)[:2], [waiting, today])  # an old promise does not hold up today's student

    def test_a_first_call_comes_before_a_second_try(self):
        """Or the same new students are called again and again, and others never."""
        desk = self.new_desk()
        never_called = self.enquire(desk, phone="0000000001")
        desk.advance(NOON + timedelta(hours=1))
        no_answer = self.enquire(desk, phone="0000000002")
        self.assertEqual(self.order(desk), [no_answer, never_called])
        desk.record_call(no_answer, "no_answer")
        desk.advance(NOON + timedelta(hours=3))  # the two hours are over, so we may try again
        self.assertEqual(desk.why_not_call(desk.student(no_answer)), "")
        self.assertEqual(self.order(desk), [never_called, no_answer])
        self.enquire(desk, phone="0000000002")   # they ask again, and nobody has called since
        self.assertEqual(self.order(desk), [no_answer, never_called])

    def test_one_call_is_saved_once(self):
        """A second click on the button would make our call numbers look better than they are."""
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.record_call(ria, "connected")
        for result, reason in (("connected", "already spoken"), ("no_answer", "already spoken"), ("they_called", "already in the list")):
            with self.assertRaisesRegex(ValueError, reason):
                desk.record_call(ria, result)
        self.assertEqual(len(desk.all("SELECT * FROM calls")), 1)
        desk.advance(NOON + timedelta(hours=1))
        desk.record_call(ria, "they_called")  # an hour later it is a new call
        desk.student_says(ria, "please call me")
        desk.record_call(ria, "connected")    # and after a new message we may call again
        self.assertEqual(len(desk.all("SELECT * FROM calls")), 3)

    def test_what_happens_after_each_call(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "hostel?")
        desk.record_call(ria, "no_answer")
        self.assertIn("Bina from RankRoute tried to call you", self.last(desk, ria))
        self.assertEqual(when(desk.student(ria)["call_at"]), NOON + timedelta(hours=2))
        desk.advance(NOON + timedelta(minutes=119))
        with self.assertRaisesRegex(ValueError, "less than two hours ago"):
            desk.record_call(ria, "connected")
        desk.advance(NOON + timedelta(hours=2))
        desk.record_call(ria, "no_answer")
        self.enquire(desk)  # they are at their phone, so there is no need to wait
        desk.record_call(ria, "no_answer")
        desk.student_says(ria, "sorry, I missed it")
        desk.record_call(ria, "connected")
        self.assertEqual((self.order(desk), desk.student(ria)["questions"]), ([], ""))
        desk.student_says(ria, "is there a demo?")  # a new question puts them back
        self.assertEqual(self.order(desk), [ria])
        desk.record_call(ria, "wrong_number")       # someone else's phone: nothing more is sent
        self.assertEqual((self.order(desk), desk.student(ria)["stopped"]), ([], 1))
        with self.assertRaises(ValueError):
            desk.counsellor_says(ria, "Hello?")
        with self.assertRaises(ValueError):
            desk.record_call(ria, "maybe")


class RankRoutesFiles(DeskTest):
    HEADERS = {"enquiries": "enquiry_id,centre,source,course,student_name,phone,created_at,assigned_to,lost_reason,note",
               "calls": "call_id,enquiry_id,counsellor,called_at,result,seconds",
               "admissions": "admission_id,student_name,phone,centre,course,admitted_at,fee_paid"}

    def folder(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in self.HEADERS:
            self.write(folder.name, name)
        return Path(folder.name)

    def write(self, folder, name, *rows):
        (Path(folder) / f"{name}.csv").write_text("\n".join([self.HEADERS[name], *rows]), encoding="utf-8")

    def open(self, folder, file=":memory:"):
        desk = Desk(file)
        self.addCleanup(desk.db.close)
        desk.connect(folder)
        return desk

    def test_messy_rows_are_set_aside_with_a_reason_and_the_rest_carry_on(self):
        folder = self.folder()
        self.write(folder, "enquiries",
                   "R6,MG Road,Website,JEE one-year,Late Row,00000 12349,2026-11-27 14:00:00,Asha,,",
                   "R1,MG Road,Website,JEE one-year,Ria Shah,00000 12345,2026-11-27 12:00:00,Asha,,",
                   "R1,MG Road,Website,JEE one-year,Ria Shah,00000 12345,2026-11-27 12:03:00,Asha,,",
                   "R2,MG Road,Website,JEE one-year,Bad Phone,12,2026-11-27 12:04:00,Asha,,",
                   "R3,MG Road,Website,JEE one-year,,00000 12346,2026-11-27 12:05:00,Asha,,",
                   "R4,MG Road,Website,JEE one-year,Bad Date,00000 12347,27th Nov,Asha,,",
                   "R5,MG Road,Website,,Short Row,00000 12348,2026-11-27 12:06:00",
                   "R1,MG Road,Website,JEE one-year,Used Number,00000 12350,2026-11-27 12:07:00,Asha,,",
                   ",MG Road,Website,JEE one-year,No Number,00000 12351,2026-11-27 12:08:00,Asha,,")
        self.write(folder, "calls", "C1,R1,Asha,tomorrow,connected,60")
        desk = self.open(folder)
        desk.advance(NOON + timedelta(hours=1))
        self.assertEqual([(s["name"], s["owner"]) for s in desk.all("SELECT * FROM students")], [("Ria Shah", "Asha"), ("Short Row", "Asha")])
        self.assertEqual(sorted(p["why"] for p in desk.all("SELECT why FROM problems")),
                         ["Another student already has this enquiry_id", "The date could not be read", "The date could not be read",
                          "The enquiry_id is missing", "The phone number must have 10 digits", "The student's name is missing"])

    def test_a_student_who_joined_is_left_in_peace(self):
        folder = self.folder()
        self.write(folder, "enquiries", "R1,MG Road,Website,JEE one-year,Ria Shah,00000 12345,2026-11-27 12:00:00,Asha,,")
        self.write(folder, "admissions", "A1,Ria Shah,+91 00000 12345,MG Road,JEE one-year,2026-11-27 15:00:00,48000", "A2,,12,,,2026-11-27 16:00:00,")
        desk = self.open(folder)
        desk.advance(NOON + timedelta(days=3))
        self.assertEqual((desk.student(1)["closed_why"], len(self.sent(desk, 1))), ("Joined RankRoute", 1))
        desk.receive("Ria Shah", "00000 12345", "MG Road", "JEE one-year")  # the same form again
        for contact in (lambda: desk.counsellor_says(1, "Please join us"), lambda: desk.record_call(1, "connected")):
            with self.assertRaisesRegex(ValueError, "already joined"):
                contact()
        self.assertEqual((len(self.sent(desk, 1)), self.order(desk, "MG Road")), (1, []))
        desk.student_says(1, "which course is best for me?")  # a real question still goes to a counsellor
        self.assertEqual(self.order(desk, "MG Road"), [1])
        self.assertNotIn("What time", self.last(desk, 1))
        self.assertIn("Already joined", self.hints(desk, 1))  # who only answers it
        desk.counsellor_says(1, "Let us check that together")
        so_far = len(self.sent(desk, 1))
        desk.receive("Ria Shah", "00000 12345", "MG Road", "JEE one-year")
        self.assertEqual((len(self.sent(desk, 1)), self.order(desk, "MG Road")), (so_far, []))
        desk.advance(NOON + timedelta(days=5))
        desk.receive("Ria Shah", "00000 12345", "MG Road", "JEE one-year", note="Which course is best for me?")
        self.assertEqual((len(self.sent(desk, 1)), self.order(desk, "MG Road")), (so_far, [1]))  # a person answers, not the assistant
        self.assertEqual(desk.started(1), 0)
        desk.record_call(1, "connected")

    def test_a_student_who_joined_can_still_ask_about_another_course(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk._joined({"phone": "00000 12345", "student_name": "Ria Shah"})
        desk.advance(NOON + timedelta(days=3))
        self.enquire(desk, course="JEE one-year")
        self.assertEqual(self.order(desk), [ria])
        self.assertIn("we have your new enquiry too", self.last(desk, ria))

    def test_a_student_in_danger_stays_on_the_list_even_after_joining(self):
        desk = self.new_desk()
        ria = self.enquire(desk)
        desk.student_says(ria, "I want to die")
        desk._joined({"phone": "00000 12345", "student_name": "Ria Shah"})
        self.assertEqual(self.order(desk), [ria])

    def test_a_restart_forgets_nothing_repeats_nothing_and_finds_new_rows(self):
        folder, row = self.folder(), "R{0},MG Road,Website,JEE one-year,Ria Shah,00000 1234{0},2026-11-27 12:00:00,Asha,,"
        self.write(folder, "enquiries", row.format(1))
        self.write(folder, "calls", "C1,R1,Asha,2026-11-27 12:30:00,no_answer,0")
        desk = self.open(folder, folder / "test.db")
        desk.advance(NOON + timedelta(minutes=30))
        desk.student_says(1, "STOP")
        desk.set_away("Asha", True)
        desk.db.close()

        self.write(folder, "enquiries", row.format(1), row.format(2))
        desk = self.open(folder, folder / "test.db")
        desk.advance(desk.now)
        self.assertEqual(desk.now, NOON + timedelta(minutes=30))
        self.assertEqual((desk.student(1)["stopped"], desk.is_away("Asha"), len(desk.all("SELECT * FROM calls"))), (1, True, 1))
        self.assertEqual([when(m["sent_at"]) for m in self.sent(desk, 2)], [desk.now])  # the new row is handled now, not in the past
        self.assertEqual(desk.student(2)["owner"], CENTRE_HEAD)  # the file says Asha, but Asha is away
        with self.assertRaisesRegex(ValueError, "only move forward"):
            desk.advance(NOON)

    def test_every_step_is_saved_at_once(self):
        """If the laptop dies a second later, nothing is forgotten."""
        file = self.folder() / "test.db"
        desk, look = self.new_desk(file=file), self.new_desk(file=file)
        ria = self.enquire(desk)
        self.assertEqual(look.student(ria)["name"], "Ria Shah")
        desk.advance(NOON + timedelta(hours=1))
        self.assertEqual(look.one("SELECT now FROM clock")["now"], "2026-11-27 13:00:00")
        desk.student_says(ria, "hostel?")
        self.assertEqual(look.student(ria)["questions"], "hostel?")
        desk.counsellor_says(ria, "Yes")
        self.assertEqual(look.student(ria)["questions"], "")
        desk.record_call(ria, "no_answer")
        self.assertEqual(len(look.all("SELECT * FROM calls")), 1)
        desk.set_away("Bina", True)
        self.assertTrue(look.is_away("Bina"))
        desk.student_says(ria, "STOP")
        self.assertEqual(look.student(ria)["stopped"], 1)

    def test_the_whole_data_pack(self):
        files = sorted((Path(__file__).parent / "data").glob("*.csv"))
        before = [hashlib.sha256(file.read_bytes()).hexdigest() for file in files]
        desk = replay()
        self.addCleanup(desk.db.close)
        r = results(desk)
        self.assertEqual((r["enquiries"], r["students"], r["rows not usable"]), (2488, 2336, 0))
        self.assertEqual((r["students who got a first reply"], r["answered at once"]), (2336, 2336))
        self.assertEqual((r["longest wait, hours"], r["started between 9 pm and 8 am"]), (0.0, 0))
        self.assertEqual(r["most started to one student (limit 3)"], 2)
        self.assertEqual(r["marked write, do not call"], 93)
        self.assertEqual({s["moved_from"] for s in desk.all("SELECT moved_from FROM students")}, {"", "Thomas"})  # no false alarm about anyone else
        self.assertEqual(list(first_calls(desk).values()), [3523, "17%", "35%", 146, 91])  # as in analysis.py, without 8 who said do not call
        self.assertEqual(before, [hashlib.sha256(file.read_bytes()).hexdigest() for file in files])  # RankRoute's files are untouched

    def test_the_same_calls_in_our_order_reach_more_students(self):
        desk = replay_with_our_list()  # compare with the end of the test above
        self.addCleanup(desk.db.close)
        self.assertEqual(list(first_calls(desk).values()), [3521, "27%", "56%", 24, 15])

    def test_the_numbers_we_present(self):
        printed = io.StringIO()
        with redirect_stdout(printed):
            analysis.main()
        for words in ("2336 students, 252 joined (10.8%)", "0 to 1: 391, 26.6%, 17%", "1 to 4: 92, 20.7%", "4 to 24: 963, 9.3%", "24 to 48: 469, 6.6%",
                      "48 to 10000: 267, 3.0%, 40%", "never called: 154, 0.0%", "usual wait 18.6 hours, called within an hour 17%",
                      "everyone: called within 4 hours 25.5% joined, later 7.6%", "working hours: called within 4 hours 25.3% joined, later 6.6%",
                      "at least 2.2 times", "closed 53%, between 9 pm and 8 am 23%", "called within an hour 35%",
                      "3.0, 4.4, 5.8 new enquiries as ads grew, 7.7 calls, 33% of them repeats, 24 minutes", "[59, 76, 107, 121]",
                      "93 enquiries, 88 new students, 84 never called, 0 joined", "twice 152, given two counsellors 152", "not to call 93, called anyway 85",
                      "Instagram: joined 8.4%, enquired when closed 86%, called within 4 hours 19.0% joined, later 8.3% (42 ",
                      "others: joined 11.9%, enquired when closed 38%, called within 4 hours 26.1% joined, later 7.1%",
                      "122 more, worth Rs 57 lakh", "Rs 2381; at 15% Rs 1604", "11 more admissions, Rs 18182 each",
                      "1179 students, 10.8% joined; the other three: 1157, 10.8%"):
            self.assertIn(words, printed.getvalue())


class WholeJourney(DeskTest):
    """The path a person takes, through the real web pages: form, chat, counsellors' list, call."""

    def setUp(self):
        self.desk = app.Handler.desk = self.new_desk()
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.site = f"http://127.0.0.1:{server.server_port}"

    def get(self, path):
        with urllib.request.urlopen(self.site + path) as reply:
            self.assertEqual((reply.status, reply.headers["Content-Type"]), (200, "text/html; charset=utf-8"))  # or Hindi looks broken
            return reply.read().decode()

    def post(self, path, came_from="/", **form):
        request = urllib.request.Request(self.site + path, urllib.parse.urlencode(form).encode(), {"Referer": self.site + came_from})
        with urllib.request.urlopen(request) as reply:
            return reply.url.removeprefix(self.site), reply.read().decode()

    def refused(self, path, **form):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post(path, **form)
        return caught.exception.code, caught.exception.read().decode()

    def form(self, **changes):
        return {"name": "Ria Shah", "phone": "00000 12345", "centre": "Riverside", "course": "NEET two-year", "source": "Website", **changes}

    def test_from_enquiry_to_call(self):
        self.assertIn("Send enquiry", self.get("/"))
        ria, html = self.post("/enquiry", **self.form(note="Fees kitni hai?"))
        for words in ("Namaste Ria", 'Note on the form: "Fees kitni hai?"', "direct answer", "0 of 3", "On Bina&#x27;s list. Contact: now",
                      "Thank you. We have your enquiry.", "<h2>Needs an answer</h2>"):
            self.assertIn(words, html)
        _, html = self.post(ria + "/say", text="class 11, papa ko 6 baje ke baad call karna")
        self.assertIn("aapke father ko Friday 27 November, 6:00 pm ke baad", html)
        self.assertIn("Contact: Fri 27 Nov, 6:00 pm", html)
        self.assertIn("<strong>Do not call now.</strong> The student chose a later time", html)
        self.assertNotIn("Spoke to them", html)

        self.post("/clock", to="2026-11-27T18:30")
        html = self.get("/list?centre=Riverside")
        for words in ("<td>now</td>", "Ria Shah", "Speak to: father", "Class 11", "Needs an answer: Fees kitni hai?"):
            self.assertIn(words, html)
        html = self.post(ria + "/reply", text="Fees ki details bhej raha hoon")[1]
        for words in ("direct answer", "Spoke to them", "No answer", "Wrong number"):
            self.assertIn(words, html)
        html = self.post(ria + "/call", result="connected")[1]
        self.assertIn("Fri 27 Nov, 6:30 pm, Bina: connected", html)
        self.assertNotIn("We will not call or message", html)
        self.assertNotIn("Ria Shah", self.get("/list?centre=Riverside"))

    def test_what_the_pages_show_at_night(self):
        self.desk.advance(NIGHT)
        self.assertIn("no messages may be started", self.get("/"))
        ria, html = self.post("/enquiry", **self.form())
        self.assertIn("Fri 27 Nov, 10:30 pm, direct answer", html)
        self.assertNotIn("Not sent yet", html)
        html = self.post(ria + "/reply", text="Good evening")[1]
        self.assertIn("Good evening<small>Not sent yet. It will go Sat 28 Nov, 8:00 am", html)
        self.assertIn("<td>Sat 28 Nov, 10:00 am</td>", self.get("/list?centre=Riverside"))
        self.assertNotIn("<td>now</td>", self.get("/list?centre=Riverside"))
        html = self.post("/enquiry", **self.form(name="Om Shah", note="I want to die"))[1]
        self.assertIn("call Tele-MANAS on 14416", html)
        self.assertIn("<li class=alert>URGENT", self.get("/list?centre=Riverside"))
        self.assertIn("<td>now</td>", self.get("/list?centre=Riverside"))

    def test_after_stop_the_page_says_how_to_hear_from_us_again(self):
        ria, _ = self.post("/enquiry", **self.form())
        self.post(ria + "/say", text="STOP")
        self.assertIn("We will not call or message this number", self.post("/enquiry", **self.form())[1])
        self.assertIn("Thank you. We have your enquiry", self.post(ria + "/say", text="please call me")[1])

    def test_after_stop_the_page_says_a_waiting_message_will_not_go(self):
        self.desk.advance(NIGHT)
        ria, _ = self.post("/enquiry", **self.form())
        self.assertIn("It will go Sat 28 Nov, 8:00 am", self.post(ria + "/reply", text="I can call you at 11")[1])
        html = self.post(ria + "/say", text="STOP")[1]
        self.assertIn("I can call you at 11<small>Will not be sent. The student asked us to stop", html)
        self.assertNotIn("It will go", html)

    def test_mistakes_get_a_clear_reason_and_keep_what_was_typed(self):
        for path, form, reason in (("/enquiry", self.form(phone="123"), "must have 10 digits"), ("/enquiry", self.form(centre="Nowhere"), "no centre called"),
                                   ("/clock", {"to": "2020-01-01T10:00"}, "only move forward"), ("/clock", {}, "Invalid")):
            code, html = self.refused(path, **form)
            self.assertEqual(code, 400)
            self.assertIn(reason, html)
            if path == "/enquiry":
                self.assertIn('value="Ria Shah"', html)
                self.assertIn("<option selected>NEET two-year</option>", html)
        self.assertEqual(self.desk.all("SELECT * FROM students"), [])
        ria, _ = self.post("/enquiry", **self.form())
        for path in ("/nothing", "/student/99", "/student/99/say", ria + "/other"):
            self.assertEqual(self.refused(path, text="hi")[0], 404)
        for path in ("/nothing", "/student/99"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.get(path)
            self.assertEqual(caught.exception.code, 404)
        self.assertIn("Asha is working", self.get("/list?centre=Nowhere"))  # an unknown centre shows the first one

    def test_a_refused_action_changes_nothing(self):
        ria, _ = self.post("/enquiry", **self.form())
        self.post(ria + "/say", text="STOP")
        before = self.get(ria)
        for action, form in (("/reply", {"text": "One more thing"}), ("/reply", {"text": " "}), ("/call", {"result": "maybe"}), ("/say", {"text": "  "})):
            self.assertEqual(self.refused(ria + action, **form)[0], 400)
            self.assertEqual(self.get(ria), before)
        with patch.object(self.desk, "_reply", side_effect=ValueError("broken half way")):
            self.refused(ria + "/say", text="please call me")
        self.assertEqual(self.get(ria), before)

    def test_text_from_a_stranger_cannot_run_as_code(self):
        nasty = "<script>alert(1)</script>"
        ria, html = self.post("/enquiry", **self.form(name=nasty, note=nasty, course=nasty))
        html += self.post(ria + "/say", text=nasty)[1] + self.post(ria + "/reply", text=nasty)[1]
        self.desk._set_aside({"name": nasty}, "The date could not be read")
        html += self.get("/") + self.get("/list?centre=Riverside") + self.refused("/enquiry", **self.form(phone="1", name=nasty, note=nasty))[1]
        self.assertIn("The date could not be read", html)
        self.assertNotIn("<script", html)

    def test_very_long_messages_are_cut(self):
        ria, _ = self.post("/enquiry", **self.form(name="w" * 500, note="x" * 5000))
        self.post(ria + "/say", text="y" * 5000)
        self.post(ria + "/reply", text="z" * 5000)
        self.assertEqual((len(self.desk.student(1)["name"]), len(self.desk.note(1))), (80, 1000))
        self.assertEqual({len(m["text"]) for m in self.desk.chat(1) if m["text"][:1] in ("y", "z")}, {1000})

    def test_away_button_and_clock_buttons(self):
        ria, _ = self.post("/enquiry", **self.form())
        page, html = self.post("/away", name="Bina", away="yes", centre="Riverside")
        self.assertEqual(page, "/list?centre=Riverside")
        self.assertIn("Bina is away", html)
        self.assertIn('value="no">Mark as back', html)
        self.assertEqual(html.count('value="yes">Mark as away'), 2)
        self.assertIn("Moved from Bina", html)
        self.assertIn("Bina is working", self.post("/away", name="Bina", away="no", centre="Riverside")[1])
        for came_from, page in ((ria, ria), ("/list?centre=Riverside", "/list?centre=Riverside"), ("/nothing", "/"), ("/student/99", "/")):
            self.assertEqual(self.post("/clock", came_from, hours="1")[0], page)
        self.assertEqual(self.desk.now, NOON + timedelta(hours=4))

    def test_the_app_opens_on_the_data_pack_and_remembers_after_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            desk = app.Handler.desk = app.open_desk(Path(folder) / "test.db")
            self.assertEqual(desk.now, datetime(2026, 11, 27, 11))
            html = self.get("/list?centre=Riverside")
            self.assertIn("Thomas is away", html)
            self.assertIn("Bina is working", html)
            self.assertIn("117 students to contact", html)
            self.assertEqual(html.count('<a href="/student/'), 117)  # nobody is left out of the list
            self.assertEqual(self.get("/").count('<a href="/student/'), 8)
            desk.advance(datetime(2026, 11, 27, 15))
            desk.db.close()
            desk = app.open_desk(Path(folder) / "test.db")
            self.assertEqual(desk.now, datetime(2026, 11, 27, 15))
            desk.db.close()

    def test_the_start_command(self):
        def start(*words):
            with patch("sys.argv", ["app.py", *words]), redirect_stdout(io.StringIO()) as printed, \
                    patch.object(ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt):  # as if we pressed Ctrl+C
                app.main()
            self.assertIn("Open http://127.0.0.1", printed.getvalue())
            self.assertIn("Everything is saved", printed.getvalue())
            desk = Desk(app.DB_FILE)
            students = len(desk.all("SELECT * FROM students"))
            self.enquire(desk)
            desk.db.close()
            return students
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "DB_FILE", Path(folder) / "test.db"), patch.object(app, "PORT", 0):
            loaded = start()
            self.assertGreater(loaded, 2000)
            self.assertEqual(start(), loaded + 1)         # it remembers what was entered
            self.assertEqual(start("--fresh"), loaded)    # and starts again only when asked
        with patch.object(app, "PORT", int(self.site.rsplit(":", 1)[1])), self.assertRaisesRegex(SystemExit, "busy"):
            app.main()

    def test_times_are_shown_correctly(self):
        for hour, minute, shown in ((0, 5, "12:05 am"), (9, 30, "9:30 am"), (12, 0, "12:00 pm"), (18, 0, "6:00 pm")):
            self.assertEqual(app.nice(datetime(2026, 11, 27, hour, minute)), f"Fri 27 Nov, {shown}")


if __name__ == "__main__":
    unittest.main()
