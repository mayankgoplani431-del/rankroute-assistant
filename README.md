# RankRoute: reply first, then call

RankRoute gets enough enquiries, but it calls students too late. The usual wait for a first call is 18.6 hours. Of the students called within an hour, 26.6% joined. After 48 hours it was 3.0%. The numbers are explained in [the one page](docs/Mayank_Goplani_RankRoute_One_Page.pdf).

This project is an assistant that replies to every new enquiry, asks what a counsellor needs to know, and puts the student on the list of a counsellor who is working. It never asks for money and never gives a fee as final. The slides are in [docs/RankRoute_Presentation.pptx](docs/RankRoute_Presentation.pptx).

## How to run it

You need Python 3.11 or newer. There is nothing to install and no account to create.

```
python app.py             the app, then open http://127.0.0.1:8000
python -m unittest        all the tests
python replay.py          all four weeks of data through the assistant
python analysis.py        every number in the one page and the slides
```

The app opens on Friday 27 November 2026, 11 am, with the data pack loaded up to that moment. Time moves only when you use the demo clock at the top of the page. `python app.py --fresh` deletes what you entered and starts again.

Messages are simulated. "Sent" means saved in a file on the laptop. Please use made-up phone numbers.

### Things to try

- Fill in the form, then write as the student: `Fees kitni hai?`, `papa ko 6 baje ke baad call karna`, `don't call me`, `STOP`.
- Send `Please call after 6 pm` as the note. The call buttons stay hidden until 6 pm.
- Set the clock to 10:30 pm and send an enquiry. It is answered at once. Then write as the counsellor: that message waits until 8 am.
- Enter the same student twice, or a brother and sister with the same phone number.
- Open the counsellors' list for Riverside. Thomas is already shown as away. Nobody told the system that Thomas had left. It noticed that the calls stopped after 9 November. Mark someone else as away and see where their students go.
- Add rows to `data/enquiries.csv` and restart. Rows it cannot use are shown below the counsellors' list, with the reason.

## How it works

```mermaid
flowchart TD
    A[New enquiry<br>from enquiries.csv or the form] --> B[Same phone and first name as before?<br>Then same chat and same counsellor]
    B --> C[On the list of a counsellor<br>who is working]
    B --> D[First reply<br>at once, even at night]
    D --> E[Student writes back]
    E --> F{Do we have<br>an answer?}
    F -->|Approved| G[Answer, then ask one question]
    F -->|Only a sample| K[Say it is a sample, and pass<br>the question to the counsellor]
    F -->|No| H[Say so, and pass the exact<br>words to the counsellor]
    G --> C
    K --> C
    H --> C
    C --> I[Counsellor calls or writes]
```

| File | What is in it |
|---|---|
| `rules.py` | Working hours, phone numbers, and how a message is read |
| `answers.json` | What the assistant may say about fees, hostel, batches and so on. `"sample": true` means made up for now, `null` means no answer yet |
| `replies.py` | All its other sentences, in English and Hinglish |
| `desk.py` | Students, messages, limits, absent counsellors and the list, saved in SQLite |
| `app.py` | The three web pages |
| `replay.py`, `analysis.py` | The data pack through the assistant and our list, and the numbers |

## The plan for RankRoute: 10 points

| Picked | Points | Why |
|---|---|---|
| Answer and guide every new enquiry (built here) | 5 | 53% of students enquire when the centres are closed |
| A call list that shows who to call next | 3 | Even in working hours, only 35% are called within an hour, and 154 students were never called |
| Pass on enquiries when a counsellor is away | 2 | 88 new students were given to Thomas, who had left. 84 were never called and none joined |

I built the first one because it helps the most students. It has to hand each student to somebody, so there is also a basic list and a basic check for absent counsellors. The full versions are the other 5 points.

| Left out for now | Points | Why |
|---|---|---|
| Double the ad budget | 2 | The last ₹2 lakh came with 11 more admissions, about ₹18,000 each, so ads may still be worthwhile. But new students would join the same slow queue. Decide again after four weeks |
| Discount for joining early | 4 | "Fees too high" is the reason for 24% to 30% of lost students, whether the call was fast or slow. It does not explain the fall |
| Predict who will join | 5 | It could make counsellors ignore good students. Early calls did better for every source, so speed matters more |
| Let students book their own call or demo | 4 | The assistant already asks for a good time |
| Dashboard for centre heads | 3 | It shows the problem but does not solve it |

## Three biggest decisions

1. **Lists of phrases instead of an AI model.** It is free, works offline, gives the same answer every time and cannot invent a fee. The cost is that it understands fewer messages. So anything it does not recognise goes to a counsellor in the student's own words.
2. **The chat never holds up a call.** The student is on a counsellor's list from the first second, even if they never reply. The data is about quick calls from people, so the assistant must not come in between.
3. **One place sends every message RankRoute starts.** `_send_due()` in `desk.py` checks the limit of three, the night hours, STOP, and whether the student has already joined, just before sending.

## RankRoute's answers, and what I did with them

| I asked | RankRoute's answer | What I did |
|---|---|---|
| How soon were students called at ₹2 and ₹4 lakh? | Not recorded | I still assume that they were called sooner, because each counsellor had 3 new enquiries a day and now has about 6. Nobody can check this. If it is wrong, late calls do not explain the whole fall, but in the latest four weeks early calls still did much better |
| Are any calls or WhatsApp messages not recorded? | Assume that all calls are in the file, and that no WhatsApp was sent | No number changes. The counsellor time I assume is below |
| Can we reply to a form at night? | Yes, if the student has just sent it. The reply is not one of the three | The first reply goes at once. Our reminder, "we tried to call you" and a counsellor's own message do count, and wait for 8 am |
| Was Thomas away? Can another centre take over? | Thomas left on 9 November. A colleague at the same centre can take over | Thomas's students go to Bina and Gaurav. My suggestion about another centre is below |
| What are the approved fees, dates and other facts? | No list yet. Use samples, marked clearly, in one place | Fees, batch dates, hostel and demo classes have samples in `answers.json`. I made them up, also the ₹50,000. The assistant always says "only a sample, not final", and the counsellor gets the question. For an approved answer, change the words, delete `"sample": true`, and update `test_only_approved_facts_and_marked_samples_are_in_the_file` |
| (their extra note) | Most students wait many hours, and some are never called. The solution must deal with this | Every student gets a reply at once. On the counsellors' list, a first call now comes before a second try. The result is in [the four weeks of data](#what-the-four-weeks-of-data-show) |

**Counsellor time.** The plan starts from today's work: about 8 calls and 24 minutes of talking a day for each counsellor. I assume 20 minutes more: one or two extra calls, and up to five written replies of about 3 minutes. They also have to open the list several times a day. Nobody has measured the rest of their day, so check this in the first week.

**Another centre.** I suggest this only for Riverside. RankRoute will not hire more counsellors, so I do not count on a replacement for Thomas. Riverside has two counsellors for 390 enquiries, while the other centres have three for about 420, and most students who are still missed are there. One counsellor from Civil Lines or Model Town could call the Riverside students who have waited more than a day. I have not built this, because RankRoute should agree first.

Other assumptions:

- "Just written" means in the last hour. After that, a counsellor's answer at night also waits, and the app says so. A student in danger can always be answered.
- If a student does not write back, the assistant sends one reminder after 24 hours.
- One student is one phone number and one first name. 74 phone numbers have two first names, and I treat them as brothers and sisters.
- The limit of three messages is shared if a student enquires twice. This is stricter than the rule. A second form within a day gets no second automatic reply, but its question goes to the counsellor.
- After STOP, a new form alone does not start contact again. The page tells the student to write "please call me" if they want us back.
- "Please call after 6 pm" is the most common note (144 enquiries). I read it as a lasting wish, so after a missed call we try again after 6 pm the next working day. On a Sunday it means Monday after 6 pm.
- "Don't call me today" and "don't call till Monday" move the call. "Don't call me" stops calls. If a "no" is hard to place, such as "don't call my father", we do not call until the counsellor has written, and then we wait a day for the answer. The counsellor's notes no longer say to speak to the father.
- If the student wants a time when we are closed, such as "after 9 pm", we ask for another time and wait one day for the answer.
- Counsellors call only from 10 am to 7 pm, Monday to Saturday. After a missed call we wait two hours, unless the student writes to us or sends the form again, because then they are at their phone. In the data pack the shortest gap was three hours.
- A student who has joined can still ask a question. The counsellor is told that they have already joined, and nothing else is sent.
- Calls in RankRoute's own files are kept as they happened, even when the student had asked not to be called.
- A counsellor is away if someone marks them away, or if they made no call for 4 working days while others at the centre did. In the data pack this finds only Thomas.
- If a whole centre is away, the centre head gets the students.
- Two-year courses start in Class 11. One-year courses are for Class 12 or after. This only gives the counsellor a hint.
- A student who may be in danger is given Tele-MANAS (14416), the government's free helpline, and 112. RankRoute should approve these words.

## What could go wrong, and which test catches it

| What could hurt a student or RankRoute | Test |
|---|---|
| A student in danger gets a sales reply, or nobody is told | `test_help_at_once_and_first_on_the_list`, `test_danger_written_on_the_form` |
| They say it in words the assistant does not know | `test_words_it_does_not_know_still_get_a_safe_reply_and_a_person` |
| Some students are never called, while others are called again and again | `test_a_first_call_comes_before_a_second_try`, `test_the_same_calls_in_our_order_reach_more_students` |
| It invents a fee or another fact | `test_it_never_invents_a_fact_and_a_person_gets_the_question`, `test_only_approved_facts_and_marked_samples_are_in_the_file` |
| A parent takes a sample fee as the real one | `test_a_sample_is_never_final_and_a_person_gets_the_question` |
| It promises a rank, takes money or pretends to be a person | `test_no_promises_no_payments_no_pretending` |
| Messages or calls continue after STOP, or start again because of a repeated form | `test_stop_means_stop`, `test_asking_for_a_call_after_stop_brings_them_back` |
| An ordinary question is taken as STOP and the student is lost | `test_an_ordinary_message_never_ends_the_conversation` |
| We start messages between 9 pm and 8 am | `test_a_night_enquiry_is_answered_at_night_but_our_own_messages_wait_for_8am`, `test_an_enquiry_that_reaches_us_late_at_night_waits_for_8am`, `test_a_late_answer_waits_for_8am_unless_the_student_is_in_danger`, `test_the_whole_data_pack` |
| More than three messages | `test_never_more_than_three_messages_even_if_they_enquire_again` |
| Someone who asked us not to call is called | `test_do_not_call`, `test_do_not_call_is_kept_until_they_ask_for_a_call`, `test_a_no_we_cannot_place_stops_calls_until_a_person_has_asked` |
| The wrong parent is called, or at the wrong time | `test_the_right_person_at_the_right_time`, `test_a_parent_they_no_longer_want_is_not_called`, `test_nobody_calls_before_the_time_they_chose`, `test_not_today_means_not_today`, `test_nobody_calls_when_the_centre_is_closed`, `test_a_time_when_nobody_works_is_not_promised`, `test_a_date_it_does_not_work_out_goes_to_a_person` |
| Two counsellors call the same student | `test_a_second_enquiry_joins_the_first` |
| One call is saved twice because of a second click | `test_one_call_is_saved_once` |
| We call again and again after a missed call | `test_what_happens_after_each_call` |
| One child's STOP also stops messages to the brother or sister | `test_a_brother_and_sister_on_one_phone_stay_separate` |
| Students wait for a counsellor who is away | `test_marked_away`, `test_silent_for_four_working_days_while_colleagues_call`, `test_a_returning_student_does_not_go_to_someone_who_is_away` |
| A student who has joined still gets messages | `test_a_student_who_joined_is_left_in_peace` |
| A student is missing from the counsellors' list | `test_the_app_opens_on_the_data_pack_and_remembers_after_a_restart` |
| A simple question about parking gets a worrying reply | `test_an_everyday_question_gets_a_plain_reply` |
| One bad row stops everything, or disappears without a reason | `test_messy_rows_are_set_aside_with_a_reason_and_the_rest_carry_on` |
| A restart forgets a STOP or repeats messages | `test_a_restart_forgets_nothing_repeats_nothing_and_finds_new_rows`, `test_every_step_is_saved_at_once` |
| RankRoute's own files are changed | `test_the_whole_data_pack` |
| Text typed by a stranger runs as code on a counsellor's screen | `test_text_from_a_stranger_cannot_run_as_code` |
| We show Sandhya a wrong number | `test_the_numbers_we_present` |

The whole journey, from the form to the counsellor's call, is `test_from_enquiry_to_call`. It uses the real web pages.

## What the four weeks of data show

All 2,336 students get a first reply at once, day or night. The assistant starts two messages at most, so one is left for the counsellor. It starts none at night.

A reply is not a call. So `replay.py` also takes RankRoute's 3,523 calls, at the same times and by the same counsellors, and gives each one to the first student on our list (two calls had nobody left to call):

| | As it happened | In the order of our list |
|---|---|---|
| Called within an hour | 17% | 27% |
| Called within an hour, if they enquired in working hours | 35% | 56% |
| Never called, without those who said "do not call" | 146 | 24 |
| Of these, at Riverside | 91 | 15 |

With 8 more students who had said "do not call", the 146 are the 154 in the one page. This is an estimate, because each call keeps its real result (answered or not) but goes to another student.

This shows that the assistant is quick and keeps the rules, and that the same calls can reach more students. It does not show that more students will join. Early calls and admissions go together in the data, but that is not proof. So I suggest a four-week test: MG Road, College Street and Ring Road use it, and the other three centres carry on as now. Both groups have the same joining rate today (10.8% of students). Riverside is in the second group and will get help in these weeks, so I would also compare each centre with its own November. Some students join a few days after their call, so I would count once more a week later.

## What I would do next

1. Get approved fees, dates and other facts, and replace the samples. No real student should see a sample.
2. Decide who looks at urgent messages at night. Now they wait on the list until someone opens it.
3. Run the four-week test before adding anything else.
4. Each week, read the messages it did not understand and add those phrases.
5. Before real use, connect an approved WhatsApp number, add logins for counsellors, and decide how long students' details are kept. At present anyone using this laptop can see every student.

Known limits:

- **It cannot be trusted to recognise distress.** In a trial of ten sad messages that are not on its list, such as "I wish I was never born", it recognised none. So every message it does not understand gets the helpline number in the reply and goes near the top of a counsellor's list. A sad message that also has a word it knows, such as "fees", can still get an ordinary reply.
- An everyday question with words it does not know, such as "Is there a swimming pool?", also gets the helpline number. This looks odd, but it is safer than missing a student in distress. Common ones, such as parking and library, are in `answers.json` and get a plain reply.
- Among the students we have not called yet, the newest come first, because quick calls work best. So an old one can still be missed, like the 24 above. The full call list (3 points in the plan) should tell the centre head about anyone who has waited more than a day.
- It understands times, "today", "tomorrow" and days of the week. It does not work out dates such as "2 December", or "in an hour". A counsellor reads those.
- It does not understand unusual spellings or sarcasm. A few Hindi words work, but it replies in Hinglish.
- On WhatsApp, a brother and sister would share one chat, so it would have to ask who is writing. Here each student has a separate page.
