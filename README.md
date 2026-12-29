# RankRoute: reply first, then call

RankRoute gets enough enquiries, but it calls students too late. The usual wait for a first call is 18.6 hours. Of the students called within an hour, 26.6% joined. After 48 hours it was 3.0%. The numbers are explained in [the one page](docs/Mayank_Goplani_RankRoute_One_Page.pdf).

This project is an assistant that replies to every new enquiry, asks what a counsellor needs to know, and puts the student on the list of a counsellor who is working. It never asks for money and never guesses a fee. The slides are in [docs/RankRoute_Presentation.pptx](docs/RankRoute_Presentation.pptx).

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
- Set the clock to 10:30 pm and send an enquiry. The first reply waits until 8 am, but a question typed in the chat is answered at once.
- Enter the same student twice, or a brother and sister with the same phone number.
- Open the counsellors' list for Riverside. Thomas is already shown as away, because there are no calls from Thomas after 9 November. Mark someone else as away and see where their students go.
- Add rows to `data/enquiries.csv` and restart. Rows it cannot use are shown below the counsellors' list, with the reason.

## How it works

```mermaid
flowchart TD
    A[New enquiry<br>from enquiries.csv or the form] --> B[Same phone and first name as before?<br>Then same chat and same counsellor]
    B --> C[On the list of a counsellor<br>who is working]
    B --> D[First reply<br>waits for 8 am if it is night]
    D --> E[Student writes back]
    E --> F{Do we have an<br>approved answer?}
    F -->|Yes| G[Answer, then ask one question]
    F -->|No| H[Say so, and pass the exact<br>words to the counsellor]
    G --> C
    H --> C
    C --> I[Counsellor calls or writes]
```

| File | What is in it |
|---|---|
| `rules.py` | Working hours, phone numbers, and how a message is read |
| `answers.json` | What the assistant may say about fees, hostel, batches and so on. `null` means not approved yet |
| `replies.py` | All its other sentences, in English and Hinglish |
| `desk.py` | Students, messages, limits, absent counsellors and the list, saved in SQLite |
| `app.py` | The three web pages |
| `replay.py`, `analysis.py` | The data pack through the assistant, and the numbers |

## The plan for RankRoute: 10 points

| Picked | Points | Why |
|---|---|---|
| Answer and guide every new enquiry (built here) | 5 | 53% of students enquire when the centres are closed |
| A call list that shows who to call next | 3 | Even in working hours, only 35% are called within an hour |
| Pass on enquiries when a counsellor is away | 2 | 88 new students were given to Thomas after his last call. 84 were never called and none joined |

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

## What I assumed

These are my five questions to RankRoute. I have not received the answers yet, so I continued with these assumptions.

| Question | I assumed | If the answer is different |
|---|---|---|
| How soon were students called at ₹2 and ₹4 lakh? | Sooner than now, as each counsellor had fewer students | If not, late calls do not explain the fall and I must look again before RankRoute spends the points |
| Are any calls or WhatsApp messages not recorded? | No, `calls.csv` has all of them | The waiting times change. Add those records and run `analysis.py` again |
| Is a form the student's own message? | No. So our first reply counts as one of the three and waits for 8 am | Change `FORM_IS_A_MESSAGE` to `True` in `desk.py`. Both ways are tested |
| Was Thomas away? Can another centre take over? | Yes, away. Students stay at the same centre | Use the "Mark as back" button. Sharing between centres would be a small change in `_pick_counsellor()` |
| What are the approved fees, dates and other facts? | Nothing is approved except the January batch, which Sandhya mentions in the brief | Write the approved answers in `answers.json` and add their names in `test_only_approved_facts_are_in_the_file` |

Other assumptions:

- One student is one phone number and one first name. 74 phone numbers have two first names, and I treat them as brothers and sisters.
- The limit of three messages is shared if a student enquires twice. This is stricter than the rule.
- After STOP, a new form alone does not start contact again. The page tells the student to write "please call me" if they want us back.
- "Please call after 6 pm" is the most common note (144 enquiries). I read it as a lasting wish, so after a missed call we try again after 6 pm the next working day.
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
| It invents a fee or another fact | `test_it_never_invents_a_fact_and_a_person_gets_the_question`, `test_only_approved_facts_are_in_the_file` |
| It promises a rank, takes money or pretends to be a person | `test_no_promises_no_payments_no_pretending` |
| Messages or calls continue after STOP, or start again because of a repeated form | `test_stop_means_stop`, `test_asking_for_a_call_after_stop_brings_them_back` |
| An ordinary question is taken as STOP and the student is lost | `test_an_ordinary_message_never_ends_the_conversation` |
| Messages between 9 pm and 8 am | `test_a_night_enquiry_waits_for_8am`, `test_the_whole_data_pack` |
| More than three messages | `test_never_more_than_three_messages_even_if_they_enquire_again` |
| Someone who asked us not to call is called | `test_do_not_call_is_kept_until_they_ask_for_a_call`, `test_a_no_we_cannot_place_stops_calls_until_a_person_has_asked` |
| The wrong parent is called, or at the wrong time | `test_the_right_person_at_the_right_time`, `test_a_parent_they_no_longer_want_is_not_called`, `test_nobody_calls_before_the_time_they_chose`, `test_not_today_means_not_today`, `test_nobody_calls_when_the_centre_is_closed`, `test_a_time_when_nobody_works_is_not_promised` |
| Two counsellors call the same student | `test_a_second_enquiry_joins_the_first` |
| We call again and again after a missed call | `test_what_happens_after_each_call` |
| One child's STOP also stops messages to the brother or sister | `test_a_brother_and_sister_on_one_phone_stay_separate` |
| Students wait for a counsellor who is away | `test_marked_away`, `test_silent_for_four_working_days_while_colleagues_call`, `test_a_returning_student_does_not_go_to_someone_who_is_away` |
| A student who has joined still gets messages | `test_a_student_who_joined_is_left_in_peace` |
| A student is missing from the counsellors' list | `test_the_app_opens_on_the_data_pack_and_remembers_after_a_restart` |
| A simple question about parking gets a worrying reply | `test_an_everyday_question_gets_a_plain_reply` |
| One bad row stops everything | `test_messy_rows_are_set_aside_with_a_reason_and_the_rest_carry_on` |
| A restart forgets a STOP or repeats messages | `test_a_restart_forgets_nothing_repeats_nothing_and_finds_new_rows`, `test_every_step_is_saved_at_once` |
| RankRoute's own files are changed | `test_the_whole_data_pack` |
| Text typed by a stranger runs as code on a counsellor's screen | `test_text_from_a_stranger_cannot_run_as_code` |
| We show Sandhya a wrong number | `test_the_numbers_we_present` |

The whole journey, from the form to the counsellor's call, is `test_from_enquiry_to_call`. It uses the real web pages.

## What the four weeks of data show

All 2,336 students get a first reply. 1,808 of them (77%) get it at once. The other 528 enquired between 9 pm and 8 am and get it at 8 am. No message is started at night, and nobody gets more than three.

This shows that the assistant is quick and keeps the rules. It does not show that more students will join. Early calls and admissions go together in the data, but that is not proof. So I suggest a four-week test: MG Road, College Street and Ring Road use it, and the other three centres carry on as now. Both groups have the same joining rate today (10.8% of students).

## What I would do next

1. Get the answers to the five questions and fill in `answers.json`.
2. Decide who looks at urgent messages at night. Now they wait on the list until someone opens it.
3. Run the four-week test before adding anything else.
4. Each week, read the messages it did not understand and add those phrases.
5. Before real use, connect an approved WhatsApp number, add logins for counsellors, and decide how long students' details are kept. At present anyone using this laptop can see every student.

Known limits:

- **It cannot be trusted to recognise distress.** In a trial of ten sad messages that are not on its list, such as "I wish I was never born", it recognised none. So every message it does not understand gets the helpline number in the reply and goes near the top of a counsellor's list. A sad message that also has a word it knows, such as "fees", can still get an ordinary reply.
- An everyday question with words it does not know, such as "Is there a swimming pool?", also gets the helpline number. This looks odd, but it is safer than missing a student in distress. Common ones, such as parking and library, are in `answers.json` and get a plain reply.
- The list shows new enquiries before old ones, because quick calls work best. On a busy day the oldest stay at the bottom. The full call list (3 points in the plan) should solve this.
- It does not understand unusual spellings or sarcasm. A few Hindi words work, but it replies in Hinglish.
- On WhatsApp, a brother and sister would share one chat, so it would have to ask who is writing. Here each student has a separate page.
