# Procedure 2: Read a message like an analyst, not like the person it was sent to

Run it on every email, letter, call note or official document from the other side, before you answer.
A message is written to make you do or feel something. Read what it does before you read how it sounds.

## A. Facts first, tone later

Split the message into five lists:

1. what it claims as fact;
2. what it demands, and by when;
3. what it says the law or a rule is;
4. where it presses on feelings or on how you look to others;
5. what is missing.

Tone comes in only at step C.

## B. Five questions about every message

The old question of communication research (Lasswell, 1948): who says what, through which channel, to whom, with
what effect.

- **Who speaks?** A named person, "the team", "management", an address that cannot be answered, a law firm? Who
  approved it? Who gains? Has this source been right before?
- **What does it say?** The main argument and the lesser ones. What is stated, what is only hinted, what is plainly
  left out. Which pull it uses: authority, a threatened consequence, the crowd, loyalty, your own interest. Which
  signs of weight: a letterhead, "formal notice", "final warning", an Act named with no section.
- **Who is it for?** You, a file, a later tribunal, the landlord? Who is copied in, and why?
- **Which channel, and when?** Late on a Friday, copied widely, a phone call in place of writing, a portal that
  keeps no history.
- **What should it make you do?** Pay, wait, stop asking, sign, go to another channel, doubt yourself. And what
  happens to you if you do it?

## C. Pressure checklist

Tick what is there, and copy the exact words beside each tick:

1. A hurry or a deadline with no rule behind it.
2. Authority with no source ("the law says", "our policy", "the landlord's instructions").
3. A threat of cost, legal action or a bad record, with no mechanism named.
4. Isolation: "you are the only one who complains".
5. Sending you elsewhere: another form, person or "formal complaint", in place of an answer.
6. An answer to a question you did not ask.
7. "All done", "as discussed", "the matter is closed", with nothing delivered.
8. A summary that drops your points, or moves a date or an amount.
9. Denying what was said: "that was never agreed", "you misunderstood".
10. Words put in your mouth: a decision you never made is "accepted" ("we accept your withdrawal").
11. Waiting, then asking again for what you already sent.
12. Turning the proof around: "prove it", "you did not tell us".
13. Charm after a refusal, or making it small, so you lower your guard.
14. A claim about the law, a date, an amount or an owner that you cannot check. Treat each one as a guess until a
    first-hand source confirms it: the Act (`fieldkit lex find WORDS`), the contract, a register, a bank record.

`fieldkit lex silence` and `fieldkit lex thread` find the unanswered points and the tactics that show in the wording.
Steps B and C find what they cannot. Write a tick in your notes, never in your reply: the reply stays cool.

## D. Decide: whether, when, how

- **Whether.** Does it need an answer at all? A message that only presses, with no demand, may need only a dated
  note in your file. Answer what carries a right, a deadline or an admission.
- **When.** Inside the real deadline, not their invented one. Sleep on anything that makes you angry.
- **How.** In writing, on your original points: short, numbered, one request per line, each with its date. Repeat
  the unanswered points word for word (`fieldkit lex thread` prints them). Quote their words back. Give the section
  and its address.
- **Which argument.** The true one that scores highest in Procedure 1, step 6.
- **Who else sees it.** Add a scheme or regulator only when the step is real and lawful.

A shape for the reply that works: what their message or the contract says (the exact quote); what that means in
law; what you are not obliged to do; the passage that protects you (quoted, with its address); the one thing you
ask for, and by when.

## E. Record

Date, time, channel, who, what was claimed, what was asked, what was answered, what stayed silent. Keep the original
files. Keep each message of the exchange as a plain text file, then:

    fieldkit lex thread --me mine1.txt --them theirs1.txt --me mine2.txt --them theirs2.txt

General information, not legal advice. The person decides what is sent; nothing is sent by a tool or a model.
