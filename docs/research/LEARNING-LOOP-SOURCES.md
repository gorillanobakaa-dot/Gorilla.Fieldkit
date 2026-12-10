# The learning loop: sources

The papers behind "The learning loop" in [VISION.md](../VISION.md). Each entry says, in plain words, what the paper
found and what Fieldkit takes from it. The summaries are ours, not quotes. Fieldkit trains no model: it applies
these ideas to its own scripts, gates and signatures, where "learning" means a check that did not exist before.

The core mapping, in one line each:

- A red CI run is a **verifiable reward**: a program says pass or fail, no opinion needed.
- A failure seen a second time must become a **deterministic gate** (a preflight check or a test): the fix becomes a
  script.
- Lessons live in files that every session and every agent loads (signatures, gates, YAML), so nothing is
  **forgotten** when a session ends.

## Recursive self-improvement

**arXiv 2609.26457, Recursive self-improvement of AI research agents (Srikanth et al.).** An agent edits its own
code, scores each version on held-out tasks and keeps only the winners. In eight unattended days it found seven
improvements, and reward hacking dropped although nobody aimed at it.
*Fieldkit takes:* change the harness only through a measured test (CI on a held-out suite), keep a change only when
it scores, and run the loop unattended for days.

**arXiv 2609.14858, Dream-RSI (Zheng et al.).** A thin layer makes the search strategy explicit, and the record of
past attempts is used as a cheap simulator to try new strategies offline before using them live.
*Fieldkit takes:* the CI history is the simulator. Replay past red runs against a new gate locally (seconds, no CI
minutes) before trusting it: `ship preflight` runs the static gates CI would run, before the push.

## Self-improvement and verifiable rewards (RLVR)

**arXiv 2603.25681, Self-improvement of LLMs, an overview (Yang et al.).** Self-improvement is a closed loop with four
stages (gather data, select it, optimize, refine at use time) and an evaluation layer watching all four.
*Fieldkit takes:* the same four stages. Gather = capture and the CI logs; select = triage signatures and the repeat
count; optimize = a new gate or test; refine = preflight at push time. The evaluation layer is the repeat-failure
rate in `fieldkit review`.

**arXiv 2609.23457, RLVR², rubric-based ranking (Li et al.).** Mixing several scores into one sum hides trade-offs;
ranking each criterion separately and then combining works better.
*Fieldkit takes:* never collapse CI into one green/red number. Rank failure classes by count, each on its own line
(docs/LESSONS.md), and fix the top class first.

**arXiv 2609.28765, RLVR for small search agents (Jayadas et al.).** A 0.8B model improved a lot with verifiable
rewards, but the plain sparse pass/fail reward was the worst design; small models need their own reward design.
*Fieldkit takes:* a bare "CI red" is too sparse for a small model to learn from. Every refusal names the gate, the
file and the exact fix command, so a small local model can act on it.

## Continual learning

**arXiv 2605.15053, TFGN (Ganguli).** New learning is written only to a separate part of the model, so earlier skills
are not overwritten.
*Fieldkit takes:* lessons are added, never rewritten: a new signature or gate is appended to its YAML file, and an
old gate is never weakened (CORE hard line).

**arXiv 2502.07274, Forget Forgetting (Cho et al.).** When storage is plentiful, simple replay of old examples beats
clever methods at a fraction of the compute.
*Fieldkit takes:* keep every failure (zero-loss capture) and replay it cheaply: each gate keeps the case that made it
as a test fixture, so the old failure is re-checked on every run.

## Self-correction

**arXiv 2511.13297, CorrectAD (Ma et al.).** An agent describes the failures it sees, generates more cases like them
and retrains, correcting about half of the failures.
*Fieldkit takes:* from one failed run, write the check that finds the whole class (all stale generated files, not
just cmdtree.json).

**arXiv 2509.25238, PALADIN (Vuddanti et al.).** On a tool error the agent looks up the nearest case in a bank of
about 55 known failures and runs its recovery; recovery rose from about 33% to about 90%.
*Fieldkit takes:* this is exactly `fieldkit triage`: a bank of signatures, each with a recovery. The gap was that a
recovery stayed advice; now a second sighting requires a gate.

## Meta-learning

**arXiv 2604.00830, Meta-TTL (Lou et al.).** The rules an agent uses to improve itself can themselves be learned and
scored across tasks, instead of hand-written.
*Fieldkit takes:* score the learning rule itself: the repeat-failure rate says whether the lesson loop works.

**arXiv 2603.17187, MetaClaw (Xia et al.).** Failures are turned into reusable skills with no downtime, and heavier
updates run when the user is away.
*Fieldkit takes:* a lesson is turned into a gate during the work, and heavy jobs (batch merges, shard runs) run in
the keeper while sessions are idle.

**arXiv 2603.03680, MAGE (Yang et al.).** The reward is the change between one attempt and the next, which teaches
the agent to use what it learned earlier.
*Fieldkit takes:* measure the difference between runs: a failure class that comes back after its gate exists is a
broken gate, and is reported as such.
