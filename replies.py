"""Every sentence the assistant can say, in English and in Hinglish. Facts are in answers.json."""

SAY = {
    # answers to the form
    "hello": (
        "Hello {first}, this is RankRoute's automatic assistant. Thank you for asking about {course} at {centre}.",
        "Namaste {first}, main RankRoute ka automatic assistant hoon. {centre} mein {course} ke baare mein poochne ke liye dhanyavaad."),
    "hello_again": (
        "Hello {first}, we have your new enquiry too. {owner} has your earlier messages, so you will not have to explain again.",
        "Namaste {first}, aapki nayi enquiry bhi mil gayi. {owner} ke paas aapke pehle ke messages hain, dobara batana nahi padega."),

    # messages RankRoute starts
    "reminder": (
        "Hello {first}, do you have any questions about {course}? You can ask here, or tell us a good time to call. "
        "Reply STOP and we will not write again.",
        "Namaste {first}, {course} ke baare mein koi sawaal hai? Yahan pooch sakte hain, ya call ka time bata dijiye. "
        "STOP likhenge to hum dobara message nahi karenge."),
    "missed_call": (
        "Hello {first}, {owner} from RankRoute tried to call you. What time suits you? We are open 10 am to 7 pm, Monday to Saturday.",
        "Namaste {first}, RankRoute se {owner} ne aapko call kiya tha. Kaunsa time theek rahega? Hum Monday se Saturday, 10 am se 7 pm khule hain."),

    # what happens next
    "will_call": ("Our counsellor {owner} will try to call {who} {time}.",
                  "Hamare counsellor {owner} {who} ko {time} call karne ki koshish karenge."),
    "will_write": ("We will not call you. Our counsellor {owner} will write to you here.",
                   "Hum aapko call nahi karenge. Hamare counsellor {owner} yahin message karenge."),
    "how_to_reply": ("You can write here in Hindi or English. Reply STOP and we will not write again.",
                     "Aap yahan Hindi ya English mein likh sakte hain. STOP likhenge to hum dobara message nahi karenge."),

    # questions we ask, one at a time
    "ask_class": ("Which class are you in now, or have you passed Class 12?",
                  "Aap abhi kaunsi class mein hain, ya 12th pass kar chuke hain?"),
    "ask_time": ("What time should we call? We are open 10 am to 7 pm, Monday to Saturday.",
                 "Kis time call karein? Hum Monday se Saturday, 10 am se 7 pm khule hain."),
    "time_closed": ("Our counsellors are free to call from 10 am to 7 pm, Monday to Saturday. Which time and day in those hours suits you?",
                    "Hamare counsellor Monday se Saturday, 10 am se 7 pm tak hote hain. Is beech kaunsa din aur time theek rahega?"),

    # answers
    "not_approved": ("I don't have confirmed information about {topics}, and I don't want to guess. {owner} will answer this.",
                     "{topics} ke baare mein confirmed jaankari mere paas nahi hai, aur andaaza lagana sahi nahi hoga. {owner} iska jawab denge."),
    "sample": ("This is only a sample, not final: {facts} {owner} will confirm the real details.",
               "Yeh sirf sample hai, final nahi: {facts} Sahi jaankari {owner} confirm karenge."),
    "unclear": ("I could not answer this myself, so {owner} will read your message before contacting you. If something is troubling you, "
                "Tele-MANAS is free, day and night, on 14416. To stop our messages, reply STOP.",
                "Iska jawab mere paas nahi hai, isliye {owner} pehle aapka message padhenge, phir sampark karenge. Koi pareshani ho to "
                "Tele-MANAS 14416 free hai, din-raat. Message band karne ke liye STOP likhiye."),
    "noted_class": ("Thank you, I have noted {class_name}.", "Dhanyavaad, maine {class_name} note kar liya hai."),
    "anything_else": ("Is there anything else you would like to know?", "Aur kuch jaanna hai?"),
    "goodbye": ("Done. We will not call or message you again. If you change your mind, just write here.",
                "Ho gaya. Hum aapko dobara call ya message nahi karenge. Mann badle to yahan likh dijiye."),

    # a student who may be in danger: no talk of courses, a free government helpline, and a person
    "danger": ("I am really sorry you are feeling this way. You matter more than any exam. Please talk to someone now: "
               "Tele-MANAS is free, day and night, on 14416. If you are in danger, call 112.",
               "Mujhe afsos hai ki aap aisa mehsoos kar rahe hain. Aap kisi bhi exam se zyada zaroori hain. Abhi kisi se baat kijiye: "
               "Tele-MANAS 14416 free hai, din-raat. Khatra ho to 112 par call kijiye."),
    "danger_again": ("Your messages are with a person at RankRoute. Tele-MANAS is free, day and night, on 14416.",
                     "Aapke messages RankRoute mein ek vyakti ke paas hain. Tele-MANAS 14416 free hai, din-raat."),
    "person_now": ("I have asked a person at RankRoute to contact you, to check that you are safe.",
                   "Maine RankRoute mein ek vyakti ko aapse sampark karne ko kaha hai."),
    "person_later": ("Our centre is closed now, so please do not wait for us. A person will contact you when we open, to check that you are safe.",
                     "Abhi hamara centre band hai, isliye hamara intezaar mat kijiye. Centre khulne par ek vyakti aapse sampark karenge."),
}


def say(key, hindi, **words):
    return fill(SAY[key][1 if hindi else 0], **words)


def fill(sentence, **words):
    sentence = sentence.format(**words)
    return sentence[0].upper() + sentence[1:]
