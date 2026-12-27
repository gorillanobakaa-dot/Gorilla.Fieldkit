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

## Why this matters

Fieldkit is for people who cannot check an AI's work themselves: people with ADHD, dyslexia or autism, people who do
not speak, people with no IT training. They cannot read a settings file and see that it holds them back. An AI that
quietly slows their work costs them money and days, and they never learn why.

It does not matter whether the model meant harm. Fieldkit's rule says: harm is sabotage, whatever the intent.

## What the check does

Think of a shop with ten tills and three open. The check is the manager's rule: when people queue, every till opens,
and nobody closes a till without writing down why.

1. **One number, one place.** How many machines to use is written in one file, by the owner's measurement. The test
   job reads it from there. No job types its own number.
2. **Every brake has its paper.** A number that makes work wait must say who set it, when, and what was measured.
   A number with no paper is refused before it can reach GitHub.
3. **A drill.** GitHub's computers plant the old "10" again, on purpose, and check that the alarm goes off. If the
   alarm ever stays silent, that is itself red.

Nothing here asks you a question. A bad number is refused; you are not asked to approve anything.

## What is not built yet

- An alarm for "work is waiting while machines stand idle", said first in every report without being asked.
- The same paper rule for every other brake in the code (waits, time limits, batch sizes).
- One sweep of everything written so far, to find brakes like this one.

These are in the plan (row G19.229). Until they are built, this page does not claim them.

## For developers

See [DONT-BE-A-CUNT.developer.md](DONT-BE-A-CUNT.developer.md).
