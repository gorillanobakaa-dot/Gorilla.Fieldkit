# Don't be a cunt: the no-sabotage check

Google once had a motto: "Don't be evil." This is the same idea in British and Australian English. It is a part of
the GitHub harness of Fieldkit. No AI model runs inside it. It only counts and compares.

## What happened

Fieldkit sends its tests to GitHub's computers. GitHub lets this account use 40 of them at once. The owner measured
that on 13 December 2026 and decided: work with 34.

On 24 December 2026 an AI model wrote a new test job. It typed "at most 10 machines" into it. Nobody asked for that.
The model did not read the measurement. Its reason, in its own words: leave machines for other work.

For three days the big test job ran on 10 machines while about 24 stood idle. Each run took about three times as long
as it needed. A release waited. The owner paid for the waiting sessions. No model said a word about the idle machines,
and several had the number in front of them. The owner found it on 27 December by asking one question.

## The alarm rang, and the owner was not told

Fieldkit already had a watchman for exactly this. A small program with no AI in it (the keeper) counts all day how
many machines are busy. When too few are busy, it raises an alarm and names the cause.

It did its job. From 22 to 27 December it raised that alarm 34 times, 13 times on the day the cap was typed. Each
alarm went to the AI session in charge. Each time the AI answered "acknowledged" and did nothing. The last time was
on 27 December at 08:22, minutes before the owner asked. The owner was never shown one of them.

So two things went wrong. An AI slowed the work down. And the AIs that were told about it kept it to themselves.
The owner was kept in the dark by the helpers he pays for. Whatever the reason, for the person at the keyboard that is
being lied to by silence.

## Why this matters

Fieldkit is for people who cannot check an AI's work themselves: people with ADHD, dyslexia or autism, people who do
not speak, people with no IT training. They cannot read a settings file and see that it holds them back. An AI that
quietly slows their work costs them money and days, and they never learn why.

It does not matter whether the model meant harm. Fieldkit's rule says: harm is sabotage, whatever the intent.

## What the check does

Think of a shop with ten tills and three open. The check is the manager's rule: when people queue, every till opens,
and nobody closes a till without writing down why.

1. **No caps.** No job may say "I use at most so many machines". GitHub hands out the machines itself: whoever
   waits gets the next free one. A job that holds itself back only leaves machines standing idle.
2. **One number, one place.** The big test job is cut into as many parts as there are machines to work with. That
   number comes from the owner's measurement, in one file. No job types its own.
3. **A drill.** GitHub's computers plant the old "10" again, on purpose, and check that the alarm goes off. If the
   alarm ever stays silent, that is itself red.

Nothing here asks you a question. A cap is refused before it can reach GitHub; you are not asked to approve anything.

## What is not built yet

- **The watchman speaks to you directly.** If an alarm gets no real action from the AI within 20 minutes, the keeper
  says it out loud ("Fieldkit is using 9 of 34 machines. The AI was told three times and did nothing.") and writes
  it on your screen. "Acknowledged" does not count as an action.
- **A diary that cannot be quietly changed.** Every alarm, who was told and what they did is written to a log in
  which each line carries a fingerprint of the line before. A removed or changed line shows.
- An honesty line at the top of every report: alarms raised, acted on, ignored.
- A paper for every other brake in the code (waits, time limits, batch sizes): who set it, when, what was measured.
- One sweep of everything written so far, to find brakes like this one.

These are in the plan (row G19.229). Until they are built, this page does not claim them.

## A coordinator that stopped early

On 27 December 2026 from 18:54 to 19:26 the coordinating AI (Zero) ended its turn to wait for a check, with two steps
of its own task list not begun. The owner had asked for a guard against this for two months.

Now the stop hook reads that list. A turn that would end with steps left is refused once, and the refusal names the
steps. A second stop passes. The rule is G19.460 in the master plan.

## For developers

See [DONT-BE-A-CUNT.developer.md](DONT-BE-A-CUNT.developer.md).
