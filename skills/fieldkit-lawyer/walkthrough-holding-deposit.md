# A dispute from the first letter to the end: the holding deposit

This is a real dispute that this method carried from start to finish, and it ended in the tenant's favor.
Every name, place, date, amount and clause number has been removed or replaced. "Day 1" is the day the deposit was
paid. The messages shown are short, reworded examples, not the real letters. The law quoted is what the index gave; the wording that counts is always the current one at each address.

General information, not legal advice. It shows how the tools and the three procedures work together.

## The situation

A person wants to rent a room. On Day 1 they pay a holding deposit to a letting agency. A few days later the
agency sends the draft tenancy agreement. Two terms stand out:

- the tenant would pay for repairs to the heating and the appliances the landlord supplies;
- the agency would keep a set of keys and could come in whenever it chose.

The tenant wants the room, and wants those two terms changed.

## Step 1. Find the rules before writing anything

    fieldkit lex find holding deposit deadline for agreement
    fieldkit lex find holding deposit must repay landlord decides
    fieldkit lex find unfair term not binding on the consumer
    fieldkit lex find keep in repair installations space heating

What came back, with the address of each passage:

| Question | Where the index points |
|---|---|
| How long does the holding deposit hold the room? | Tenant Fees Act 2019, Schedule 2, paragraph 2: the "deadline for agreement" is the fifteenth day after the deposit is received, unless both sides agree another date in writing. |
| When must it be repaid? | Schedule 2, paragraph 3: when the tenancy is signed, when the landlord decides not to go ahead, or when no agreement is signed by the deadline. Paragraph 4: within 7 days. |
| When may they keep it? | Paragraphs 8 to 12 list the cases, among them paragraph 10: the tenant tells them the tenant has decided not to go ahead. Paragraph 5: to keep it they must give a written notice saying why, within 7 days. |
| What if the agency's own behavior is the problem? | Paragraph 13: the exceptions of paragraphs 10 to 12 do not apply when the landlord or agent behaves so that it would be unreasonable to expect the tenant to sign. |
| Is a one-sided term binding? | Consumer Rights Act 2015, section 62: an unfair term is not binding on the consumer. |
| Who repairs the heating? | Landlord and Tenant Act 1985, section 11: the landlord keeps the installations for heating and hot water in repair, in the leases that section covers. |

The picture this gives: the deposit comes back unless one of a short list of cases applies, and the case the
agency could reach for is "the tenant withdrew". So the tenant must never withdraw, and must say so in every letter.

## Step 2. The first message

Short, numbered, one request per line (Procedure 2, step D):

1. Please change the repair term so that it follows section 11 of the Landlord and Tenant Act 1985.
2. Please change the keys term: entry by appointment, with notice.
3. Please confirm who the landlord is.
4. Please confirm the date you treat as the deadline for agreement.

And one sentence that is repeated in every later message: "I remain ready and willing to sign a fair agreement."

Before sending, the signs that would show it worked (Procedure 3): each of the four points answered; a person
with authority named. Signs of failure: sent elsewhere, silence, a new demand.

## Step 3. The first reply

"Our template cannot be changed. It is company policy."

    fieldkit lex silence --asked mine1.txt --reply theirs1.txt

Four points raised, none answered. Tactic named: authority shielding ("company policy", "cannot be changed").
Procedure 2 adds what the tool cannot see: authority with no source (checklist line 2), and a writer who has no
power to change a template.

## Step 4. Know the other side (Procedure 1)

- **Outcome:** a fair agreement signed, or the deposit repaid.
- **Who can act:** not the person answering. A template is changed by a manager or a director; a refund is signed
  by whoever handles complaints.
- **What they need:** time, no complaint on record with their redress scheme, the landlord kept as a client.
- **Arguments, scored:** the section of the Act (high for a complaints officer, low for the person answering);
  the realistic consequence, the redress scheme (high); their own interest, repaying is the cheapest end (high).
- **Can this person do it?** 2 out of 10. So the next message goes to the one who can.

## Step 5. The second message, and the reply that tried to end it

The four points again, word for word, each with the date it was first raised, addressed to the manager.

The reply: "We accept your withdrawal."

The tenant had not withdrawn. This is checklist line 10: words put in your mouth. It matters because of the
law found in step 1: "the tenant decided not to go ahead" is the very case in which the deposit may be kept.
Left unanswered, that sentence becomes the agency's record of what happened.

The answer, the same day, in writing, cool:

> You write that you accept my withdrawal. I have not withdrawn. I remain ready and willing to sign a fair
> agreement, as I said in each of my messages. My four points are still unanswered; I repeat them below.

    fieldkit lex thread --me mine1.txt --them theirs1.txt --me mine2.txt --them theirs2.txt

Four points, ignored twice. The tool prints them as the list for the next message, and says what twice means:
once is an oversight, twice is a choice.

## Step 6. Stop writing letters, take the route

Procedure 3, line 4: two arguments failed in a row, so change the person and the channel, not the volume.
Procedure 1, step 6: a letter campaign scores low here, so the route the law gives is used.

- Check the dates against Schedule 2, paragraphs 3, 4 and 5: has the deadline for agreement passed with no
  agreement signed? Did a written notice saying why the deposit would be kept arrive within 7 days?
- A formal complaint to the agency, through each stage of its own complaints procedure, with the dates, the four
  unanswered points, the quoted passages and their addresses, and one request: repay the holding deposit.
- The next stage, named in the complaint with its real date: the redress scheme the agency must belong to
  (`fieldkit lex get --act uksi/2014/2359`, then `fieldkit lex find redress scheme lettings agency work`).

## How it ended

In the tenant's favor.

What decided it was not a clever letter. It was four things the method made easy to keep doing:

1. the rule was found first, with its address, so every message stood on a passage and not on a feeling;
2. the tenant never withdrew, and said so in writing every time, so the one exception the agency needed was
   never available;
3. every unanswered point was repeated word for word with its dates, so the record showed a choice, not an
   oversight;
4. when the person answering could not act, the tenant stopped arguing with them and went to who could.

## What the person did, and what the tools and the AI did

- The tools found the passages, listed the unanswered points and named the tactics. No model is needed for that.
- An AI, where there is one, read the letters with the three procedures, ran the commands and drafted the replies.
- The person decided what was sent, and sent it. Nothing is sent by a tool or a model.
