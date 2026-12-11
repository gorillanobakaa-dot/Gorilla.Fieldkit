# The vision

Why any of this exists: [PHILOSOPHY.md](../PHILOSOPHY.md).

Where Fieldkit is going, in one page. The measured gap and the work items that close it are in
[HARNESS-PLAN.md](HARNESS-PLAN.md).

## The five tests every decision passes (owner, 2026-12-10)

Every action, past, present and future (a feature, a fix, a rule, a brief, a design choice), is checked against these
five before it is made. A change that fails one is not done.

1. **Long-horizon, no approvals.** Fieldkit runs for days on any number of machines, anywhere in the world, while the
   owner sleeps. Nothing waits for a person. A worker asks its coordinator, a coordinator asks Zero, Zero decides
   inside the signed standing mandate. The few acts only the owner may do go to the inbox for one daily review, and
   the work continues around them. An owner interruption is a defect to fix, not a step.
2. **Easy for a person with ADHD and no IT background.** One short screen, the result first, plain words, no wall of
   text. Someone who cannot keep focus still knows what happened and what to do next.
3. **Usable from the terminal by that person.** Every command has a short alias a person can remember and type
   (`fk review`). Long commands with absolute paths are for models only. A person can find, filter and run any
   tool without reading source (`fk what WORDS`, `fk man NAME`).
4. **As easy for small and large models as for people.** Deterministic commands, `--json`, a `NEXT:` line, exit
   codes; a small local model can drive it as well as a large one.
5. **Every agent and provider.** Claude Code, Gorilla OpenCode with local models, Codex, Antigravity, Kiro, IBM Bob,
   Aggie and the rest, through data adapters. Never one vendor only.

## Why the five tests matter: a real example (owner, 2026-12-10)

A worker session (on Opus, a large model) finished its job and closed by asking the owner, in chat, to run this in
PowerShell:

```
cd <Fieldkit>; python -m fieldkit sync --apply; python -m fieldkit models policy sign --days 180
```

It did not tell Zero and it did not open an inbox item. The owner's words, without the swearing:

> We already agreed to coordinate through Zero and wrote it into the harness. A large model has the reasoning to
> remember that it must coordinate with Zero, and that Fieldkit must keep running on its own over a long horizon.
>
> Asking the user to run a command by hand without telling Zero is wrong. On a real network that request goes
> unnoticed on some forgotten computer in a small warehouse 20,000 miles away, on another continent.
>
> Today's setup is tiny: three computers, two of them off. A family with two parents and a few children already has
> 10 to 20 devices. A small company has about 100, spread over offices across town or the corners of a warehouse. An
> enterprise has thousands, across towns, countries, continents and time zones.
>
> When a session needs the user to run a command, the whole system blocks on that one person. And the user does not
> even notice, because they believe Fieldkit is already set up and running unattended over a long horizon, which is
> exactly how we advertise it. That is before the ADHD problem, and before "easy to use".

What every session takes from this:

- **Think at fleet scale, not at this desk.** Before any step that involves a person, picture 10, 100 or 10,000
  machines with nobody watching any of them. If the step still works there, it is allowed.
- **A person is never a step in the pipeline.** An act only the owner may do (signing, a hard line) goes to
  `fieldkit inbox add TITLE WHY COMMAND --kind hardline` plus a note to Zero, in the same turn, and the work
  continues around it. Only Zero brings it to the owner, at the daily review or a milestone.
- **Never a command in chat for the owner to run.** The owner may be asleep, away, or one of thousands of users
  who think the harness runs itself. A chat request is a request that dies unseen.
- **Model size is no excuse.** A large model is expected to remember the chain of command and the long-horizon
  goal, not only the task in front of it.
- **Easy means no homework.** Someone with ADHD, or with no IT background, should never have to find, copy and run
  a command to keep the system alive.

## The Portage standard

One command builds a whole product, unattended, the way Gentoo's Portage compiles the whole OS. Deterministic
scripts do the work; a model is called only when a step fails, and its fix becomes a script so the next run needs no
model. Measured per job:

- time close to the pre-AI script (a Firefox compile + package: about 90 min to 2 h);
- 0 owner actions (no clicks, approvals or pastes; what truly needs the owner waits in one morning inbox);
- 0 AI tokens when nothing fails, and a capped budget when something does;
- each test runs once for the change it covers; the full suite runs once, when the project is finished.

Builds go through `fieldkit emerge RECIPE`. Every project gets a recipe.

## The household works on one goal

Every device in the house is connected by a direct cable or SSH and put to work on one shared goal, even without
internet, as long as Gorilla OpenCode is installed on it. One computer runs the harness (Linux, Windows, any). When a
project starts it sees which computers are available, splits the project into pieces, each with a checkable
acceptance test, and puts the others to work. Today that means the Linux laptop (the owner's main machine), the
Windows laptop over a direct cable, and an old MacBook Air reached by SSH only. Other machines are extra firepower,
with AI (an agent worker) or without it (plain compile and test jobs that return a checked result).

## Cheap workers, an expensive reviewer

Workers (local models, Sonnet, Haiku, cloud models through Gorilla OpenCode) do the work. Claude Opus, Fable or a
local Qwen only reviews: is the piece finished and done right? The verdict is one of three: pass; explain the
mistake and send it back; or, when the worker failed twice, fix it itself. The reviewer gets a small context: the
task and the result, not the whole history.

## Teach the harness

Every fix a reviewer makes becomes a deterministic program and a test, for the same or a close enough situation, so
that a low-reasoning model handles it next time and the same task is never a bottleneck again. The same failure is
never diagnosed twice. The point of all of it: build, compile, analyze and finish projects faster.

## The learning loop (owner, 2026-12-10)

For three days about 20 sessions repeated the same CI mistakes. Capturing them was not enough: a lesson counts only
when it becomes a check that runs before the mistake can happen again. Sources, in plain words:
[research/LEARNING-LOOP-SOURCES.md](research/LEARNING-LOOP-SOURCES.md). The evidence: [LESSONS.md](LESSONS.md).

- **A red CI run is a verifiable reward.** A program says pass or fail; no opinion is needed (RLVR).
- **Second time, a gate.** When `fieldkit triage` sees a signature for the second time, its fix lands in the same PR
  as a preflight gate or a test. Advice that stays advice is not a lesson (PALADIN, CorrectAD).
- **Check before the push, in seconds.** `fieldkit ship preflight` (`fk preflight`) runs every static gate CI runs,
  before any push, and prints the exact fix. The tests still run once, in CI.
- **Never forgotten.** Lessons live in YAML files every agent loads (signatures, gates), never in one session's
  memory. Gates are added, never weakened, and each keeps the case that made it (TFGN, Forget Forgetting).
- **Measure the loop itself.** The repeat-failure rate (failures whose class already had a signature) has a target
  of 0 and is shown in `fieldkit review`. A class that returns after its gate exists is a broken gate (Meta-TTL,
  MAGE).
- **Change the harness only by measurement.** A change to the harness is kept only when CI on the held-out suite
  scores it green, and the loop runs unattended for days (recursive self-improvement, Dream-RSI).

## Long Horizon: a goal, not a queue

A long horizon task is a goal handed over and worked toward for days without the owner (design of 2026-10-22):

- **Goal loop.** A goal file holds the objective, acceptance criteria a program can check, milestones, budgets and
  the decisions only the owner may make. A planner writes the next jobs; workers do them; a separate verifier runs
  the criteria (never the worker grading itself). A criterion is a command whenever it can be one. A supervisor at
  logon resumes unfinished goals after reboots, sleep and usage-limit resets.
- **Budgets and a controlled end.** Each job has a budget of turns, wall time and dollars, with checks at 50, 80
  and 95%. Running out is a resumable pause from a checkpoint (a handoff note and a work-in-progress commit), never
  a restart from scratch.
- **Circuit breakers.** Trip when cost velocity exceeds 3x the rolling average, on identical prompts within 10 s or
  the same tool call 5 times in a row, on more than 20% 4xx errors in 5 minutes, on no progress for 20 minutes, on
  the same failure 3 times, and on heat, low disk or battery power. A rate limit is not a failure: back off and wait.
- **ETA that knows the machine.** Calibrate each machine's CPU, disk and thermal headroom, record the work units of
  every finished step, and predict a range from measured history; "unknown" when there is none, never a guess.
- **Declarative fallback chains.** Decided before the run: for a rate limit, a tripped breaker, an exhausted budget
  or a failure, the ordered list of what to try next (back off, resume, switch to a cheaper allowed model, hand off
  to the inbox). Every switch is written to the report.
- **Parallel jobs.** Each job in its own git worktree; jobs that touch the same files never run at once; concurrency
  set by cores, heat, rate limits and the cost ceiling.
- **Across machines.** One coordinator owns the goal state; a peer runs a job under a lease and returns results that
  the coordinator verifies and records. Jobs carry capability tags (OS, cores, RAM, tools) and go where they fit.
  The transport is SSH over a private cable with a restricted key and a fixed list of verbs; nothing on the cable
  reaches the internet, and a dropped link fails closed.

## One cookbook per project (owner, 2026-11-16)

Every project, past, present and future, has ONE authoritative cookbook: everything learned about setting it up,
building, patching, migrating, troubleshooting, releasing and maintaining it, for every OS it runs on. A fresh agent
with no history works from it alone. The full text, the owner's words and the design: `docs/COOKBOOK-VISION.md`
(plan rows P41a-f).
- **Two layers.** The archive keeps everything and is searched, never loaded. The cookbook keeps what is verified now
  and is loaded.
- **Runnable means automated.** A procedure that can run is a script or an emerge stage, and a lesson becomes a rule
  (a triage signature, a preflight check, a test or a guard). Prose is only for what cannot run.
- **Proof and status on every entry:** verified, experimental, deprecated or open, plus where it was last proven. An
  unproven old entry is STALE, and STALE is never used silently.
- **One registry, one write door.** `projects/<id>/project.yaml` maps a project to its repos, recipes, cookbook and
  tests; `fieldkit cookbook load ID` loads it, never a file search. `fieldkit cookbook add` is the only writer, and a
  change becomes authoritative only through a PR merged on green CI.
- **One engine per job, one plugin per project.** Code two projects need is a shared engine; project-only code lives
  in the project plugin. Duplicate tool families are merged.

## One system, later

When the items above are measured green, Fieldkit is baked into Gorilla OpenCode as one system.
