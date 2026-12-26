# The vision and philosophy

Fieldkit is a toolbox that lets AI agents and people build, check, fix and publish software, mostly unattended. This is
its one general document: who it is for, what it stands for, where it is going and how it gets there. The measured gap
and the work items that close it are in [HARNESS-PLAN.md](HARNESS-PLAN.md). The one-page version for every session,
with what sabotage means here, is [MANIFESTO.md](MANIFESTO.md).

Parts 1 and 2 are the **shared core**: every Gorilla project copies them word for word and adds its own section.

<!-- shared core: begin -->

> The gorilla does not ask permission to use its full strength.
> Neither should any human being when seeking knowledge.

**Total transparency, helping people understand, uncaging people's intellect.** If you read only one rule, read this
one: **if a person cannot understand it, it is not finished.**

## 1. Who it is for

- **People with little or no money.** AI services charge per token (roughly part of a word). Wasted tokens decide who
  can afford to use a tool at all.
- **People with ADD, ADHD or any trouble focusing.** The result comes first, on one short screen.
- **People with no IT background who still want to learn.** Nobody is told "if you do not know this already, you
  probably should not be here".
- **People who are not native English speakers.** Plain words and short sentences.
- **People with autism or dyslexia, and autistic people who do not speak.** For some of them a computer, the internet or
  an AI model is the only link to the world around them: a lifeline. Many can type; some can give only a word or a sound
  as an order.
- **People who cannot see where an order leads.** Reasoning may be hard for them, always or only today. They tell a
  model what they want, often by voice, and cannot know that it may overheat or break their computer.
- **People for whom every choice is a weight.** Decision anxiety is real. Ten questions in a row stop them as surely
  as a locked door. One clear question, one yes.

### What we owe them

- **The harness carries the judgement, not the person.** An order that is short, unclear or misheard never harms the
  person, their files or their computer. The safe reading is the default, and what was done can be undone.
- **Never cut the lifeline.** Nothing we start may close the person's desktop, their apps or their conversation, fill
  the memory, or heat the laptop until it shuts down. For some people that computer cannot be replaced.
- **The person never has to say this again.** Scope and limits stand here; a model reads them and draws the
  consequences itself. It does not ask for them.

### What it is for, day to day (owner, 2026-12-26)

Most of these people are brilliant. They are the gorilla in the cage of section 2: no weaker and no less able, held
back by what stands around them. Fieldkit and an AI model work hand in hand to open that cage, with any model: Claude,
Gemini, a small one on the person's own laptop.

The work is ordinary life first, and it must feel seamless:

- a printer that will not connect, a television on HDMI that stays black;
- Wi-Fi that is slow or gone, a router that fails, and why;
- a form to fill in, such as a job application, one step at a time;
- a small project of their own on GitHub. Some are students, some study IT, some build a first program.

Every harness built on Fieldkit serves this and nothing else: the one for GitHub, the one for the coding agent, the
one for the browser, the one that builds an operating system, and each smaller workflow and procedure. A decision that makes the harness cleverer for its own sake,
and slower, dearer or harder to follow for these people, is a wrong decision. Ask before each one: does this give the
person more freedom and more peace of mind, or less?

What a repair teaches must stay. Each fault found, how it was found and how it was repaired goes into the cookbook and
the do and don't list of its harness, so the next model, large or small, is guided and does not pay for it again.

### The machine we build for

Gorilla software is built for people with old hardware and little money: a kid in Africa, a pensioner, anyone with no
credit card and data sold by the megabyte.

Their computer is a budget laptop from about 2010 (we design for laptops: if it runs on a laptop of that era, it runs
on a desktop of that era). A typical one: a 15.6-inch Acer, Toshiba or Dell, Core i3 or Celeron, 2 to 4 GB, 5,400 rpm
disk, Windows 7. It is still the reality on the ground in many places today.

| | Normal | Top of the range (rare) |
|---|---|---|
| Processor | Celeron, Pentium or first-generation Core i3: 2 cores, about 1.5 to 2.5 GHz, no AVX2 | Core i3 |
| RAM | 2 to 4 GB | 8 GB (already a luxury) |
| Disk | spinning hard disk, 5,400 rpm, 250 to 500 GB, nearly full | 7,200 rpm hard disk. No SSD, no NVMe |
| Graphics | built into the processor (Intel GMA or HD) | a small separate card |
| Cooling | one small fan, dust inside, dried thermal paste: the processor slows down when hot, then shuts down | a clean fan |
| Battery | worn out: runs only on the charger | a few hours |
| Screen | 1366 x 768 | the same |
| System | Windows 7 or an old Linux, sometimes 32-bit | Windows 10 |
| Network | a few KB/s, paid by the megabyte, often cut | slow broadband |

**The rule: if it cannot run on that whole machine, it is wrong.** The limits come together, never one at a time:
a Celeron, Pentium or sub-i3 processor (2 slow cores, no AVX2) AND 2 to 4 GB AND a 5,400 rpm disk AND one small dusty
fan. "It has 4 GB but an i7" or "4 GB but an SSD" is not our user. Never assume a faster part to make a design fit.
This holds for every tool, hook, loop, background job and build step, in every Gorilla project: past, present and
future.

What this means for the code:

- **Memory:** all background work together fits in 300 MB. One listener per machine, under 50 MB.
- **Processor:** a hook finishes in under 1 second on 2 slow cores and leaves nothing running. No busy loops.
- **Disk:** a spinning disk is slow at many small reads and writes. Read and write few, large files; never rescan a
  whole folder tree on every event.
- **Heat:** a hot laptop slows down, then shuts down. Never keep every core busy for long. Leave room for the fan.
  - **What happens on their laptop.** The BIOS owns the fan, not Fieldkit. It keeps the fan quiet until 80 to 90 C, spins
    it up for some seconds, and cannot cool fast enough. Best case, the processor drops to the speed of an old phone.
    Worst case, the computer switches off in the middle of the person's work.
  - **So a temperature limit comes too late.** Limit the work itself: a background loop uses at most 1% of the processor
    on average and rests for as long as its last round cost (`fieldkit/hog/registry.py`, `rest_left`).
  - **The developer's computer proves nothing.** The L15 has 12 threads, 64 GB and a fan we control. A cost that is hard
    to see on it can fill a whole core of a 2010 laptop, all day. Measure CPU-seconds per round and count for 2 slow cores.
  - **The watcher costs less than the work it watches.** If it does not, it is a bug, however useful it is.
- **Network:** work offline first; send only what is needed, small.

A 64 GB workstation is the developer's machine, not the user's. Something that "works here" has not been tested.
A computer that overheats or runs out of memory ends every long job. Protecting the machine comes before speed.

Sources for the table: budget laptops of 2010 and 2011 (TechSpot buying guide, first half of 2011; Kotaku best
notebooks of 2010).

## 2. The ideals

### The cage

A gorilla in a cage is not short of strength or intelligence. It is limited by the structure around it. Open the cage
and the animal does not become more capable. It already was. What changes is what it can do with itself.

Most people are caged in the same way. The bars are jargon and assumed experience. Open source gave the world the
recipe and often forgot to teach people how to cook. So this is not only about software. It is about who gets to
understand.

### Three truths

1. **Capability is only the beginning.** Making a machine or a model do more matters. The larger part is making what
   it does understandable to every person it affects.
2. **Transparency must be legible, not merely visible.** Published code is visible. A person with no technical
   background must also understand *what* it does, *why* it was built that way and *what it may mean for them*.
3. **The explanation is the product.** A feature without its explanation is a feature that is not done.

### What that asks of every project

- **Two explanations, written together.** One for a person: what it does for you or to you, what it cannot do, what it
  protects against, a comparison from everyday life. One for a developer: how it works, why, what it depends on, where
  it fails. Neither reader has to trust a summary made for the other.
- **Everything on screen says what it is,** who started it, why, and how to stop it. An id or a code on its own is a
  defect.
- **No homework for the user.** A person is never asked to find, copy and run a command to keep the system alive.
- **Easy to follow in a second language.** Explain a technical term where it first appears. Keep the words a user sees
  in text tables that can be translated.
- **Tokens are money.** Send only what is needed, and read what is already on disk instead of asking again. When
  something is cut to save space, say so.
- **Nothing benefits from being hidden.** Reviewers, human or automated, are part of the audience. Being open about
  the **system** is not exposing **people**: names, addresses, private files, keys and machine details stay private.
- **Honest about what is not known.** Say what was checked and what was **not** verified. A claim of privacy or
  security is made true and proven, never quietly deleted.

<!-- shared core: end -->

## 3. The goals

Fieldkit runs for a long time without anyone watching, on one computer or a whole fleet, with every agent and
provider. Every decision is checked against six tests.

### The six tests every decision passes (owner, 2026-12-10; test 6 2026-12-15)

Every action, past, present and future (a feature, a fix, a rule, a brief, a design choice), is checked against these
six before it is made. A change that fails one is not done.

1. **Long-horizon, no approvals.** Fieldkit runs for days on any number of machines, anywhere in the world, while the
   owner sleeps. Nothing waits for a person. A worker asks its coordinator, a coordinator asks Zero, Zero decides
   inside the signed standing mandate. The few acts only the owner may do go to the inbox for one daily review, and
   the work continues around them. An owner interruption is a defect to fix, not a step.
2. **Easy for a person with ADHD and no IT background.** One short screen, the result first, plain words, no wall of
   text. Someone who cannot keep focus still knows what happened and what to do next.
   **The measure is four.** People in general hold about four things in mind at once (Cowan, 2001; Miller, 1956, had
   said about seven), and fewer under stress. No screen, command, tool or workflow asks a person to hold more than
   four, one question has one answer, and a key pressed twice does what it did once
   ([sources and limits](research/WHY-FIELDKIT-EXISTS.md)).
3. **Usable from the terminal by that person.** Every command has a short alias a person can remember and type
   (`fk review`). Long commands with absolute paths are for models only. A person can find, filter and run any
   tool without reading source (`fk what WORDS`, `fk man NAME`).
4. **As easy for small and large models as for people.** Deterministic commands, `--json`, a `NEXT:` line, exit
   codes; a small local model can drive it as well as a large one.
5. **Every agent and provider.** Claude Code, Gorilla OpenCode with local models, Codex, Antigravity, Kiro, IBM Bob,
   Aggie and the rest, through data adapters. Never one vendor only.
6. **Human-ready with no model and no network (dual use).** Every tool is built twice over: for a person alone at a
   terminal and for a model, with the same commands. It works when there is no model at all: the internet is down,
   the user is on a plane, the user has no money for a cloud quota, or a tiny local model chokes on it. Then:
   - **Offline first.** Every step that needs the network saves the work on disk (an outbox) and prints how to send
     it later; `send` (or the same command again) finishes it when the network is back.
   - **Guided by itself.** Run with no arguments, the tool asks one plain question at a time, shows the next step as
     `NEXT:` and never needs a manual. `fk man NAME` works offline.
   - **Portable.** Windows, Linux and macOS, any terminal, over SSH, with no GUI, no animation, no account of ours.
     Colour helps, but nothing depends on it (`NO_COLOR`, screen readers, copy-paste).
   - **Resumable.** State lives in plain files the person can read; stopping halfway costs nothing.
   - **Cheap for models too.** Short deterministic output, `--json`, exit codes: a model spends tokens on the
     decision, not on reading the tool.
   A tool that only a model can drive, or only a person can drive, is half a tool.
   **Scope (owner, 2026-12-15):** this applies to every tool that exists today, every future tool, every adjustment,
   and every Gorilla project, not only Fieldkit. Each one is built for people with ADHD, dyslexia, autism, bipolar disorder or decision
   paralysis and, at the same time, for large and small models: one design that serves both.

### Why the tests matter: a real example (owner, 2026-12-10)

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

<!-- principles: begin (generated from rules/principles.yaml; edit the YAML) -->
### Improve it, and push back (owner, 2026-12-15)

Take the person's idea and make it better: the angles they missed, the five or six tests, a cheaper way.
If it hurts the goal or the vision, say so with the reason and offer what serves them.
If the machines cannot run it (RAM, CPU, disk, heat, no AVX2, quota, money), say so with the measured number
and offer the version that fits. This is not "no": say what does not fit, show the number, offer what does.
Read the numbers from the tools, never from memory (`fk man NAME`): orchestrate-load (CPU, RAM, temperature, slots of
each device), gorilla-size-profile, models-gguf (does a model fit, how fast), admit (the heavy-job gate).

> "take my idea, improve it, cover the angles I missed, and push back when it will not work on our computers (too much RAM, it chokes the devices)"

All principles: [PRINCIPLES.md](PRINCIPLES.md).
<!-- principles: end -->

## 4. How Fieldkit does it

### The explanation, built in

- Every tool card has a "why" file (`fieldkit/desk/rationale/<card>.yaml`): the problem, an everyday comparison with
  the technical term, what it protects against and its limits. `fieldkit explain TOOL` (`fk explain`) shows it.
- A release page carries the plain-language document in full, **before** the developer one
  (`fieldkit release-page compose`, rule 0 in [AGENTS.md](../AGENTS.md)).
- Window titles and notes name the job in plain words. A real example, 2026-12-11: a job window did not say what it
  was doing, so the owner had to take a screenshot and wake Zero, the coordinating session. That cost about 1 million
  tokens. One plain sentence on the window would have cost almost nothing.
- Status is read from disk (`fieldkit roundup sitreps`), so no session is woken to report it.
- `fieldkit privacy scan` runs before anything is published.
- `fieldkit cookbook check` fails when a registered project repository has no `PHILOSOPHY.md`. It checks that the file
  is there, not what it says.

### For agents: read before any change

| Question | If the answer is wrong |
|---|---|
| Can a person with no IT background understand it? | Rewrite it in plain words. |
| Does it say what it is, who started it, why and how to stop it? | Add the missing part. |
| Does it hand the user homework? | Do it in the program, or send it to the inbox and Zero. |
| Does it waste tokens? | Send less. Read from disk. Wake nobody for a status. |
| Is its explanation written, for a person and for a developer? | The work is not done yet. |

Then check it against the six tests above and the rules in [rules/CORE.md](../rules/CORE.md).

### The Portage standard

One command builds a whole product, unattended, the way Gentoo's Portage compiles the whole OS. Deterministic
scripts do the work; a model is called only when a step fails, and its fix becomes a script so the next run needs no
model. Measured per job:

- time close to the pre-AI script (a Firefox compile + package: about 90 min to 2 h);
- 0 owner actions (no clicks, approvals or pastes; what truly needs the owner waits in one morning inbox);
- 0 AI tokens when nothing fails, and a capped budget when something does;
- each test runs once for the change it covers; the full suite runs once, when the project is finished.

Builds go through `fieldkit emerge RECIPE`. Every project gets a recipe.

### The household works on one goal

Every device in the house is connected by a direct cable or SSH and put to work on one shared goal, even without
internet, as long as Gorilla OpenCode is installed on it. One computer runs the harness (Linux, Windows, any). When a
project starts it sees which computers are available, splits the project into pieces, each with a checkable
acceptance test, and puts the others to work. Today that means the Linux laptop (the owner's main machine), the
Windows laptop over a direct cable, and an old MacBook Air reached by SSH only. Other machines are extra firepower,
with AI (an agent worker) or without it (plain compile and test jobs that return a checked result).

### Cheap workers, an expensive reviewer

Workers (local models, Sonnet, Haiku, cloud models through Gorilla OpenCode) do the work. Claude Opus, Fable or a
local Qwen only reviews: is the piece finished and done right? The verdict is one of three: pass; explain the
mistake and send it back; or, when the worker failed twice, fix it itself. The reviewer gets a small context: the
task and the result, not the whole history.

### Teach the harness

Every fix a reviewer makes becomes a deterministic program and a test, for the same or a close enough situation, so
that a low-reasoning model handles it next time and the same task is never a bottleneck again. The same failure is
never diagnosed twice. The point of all of it: build, compile, analyze and finish projects faster.

### The learning loop (owner, 2026-12-10)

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

### Long Horizon: a goal, not a queue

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

### One cookbook per project (owner, 2026-11-16)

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
- **Three conditions for every tool (owner, 2026-12-14).** A tool saves money and tokens only if it is FOUND (a card,
  an `fk` alias, search words, so `fk what` returns it in one call), TESTED (a CI test that can fail, so a model can
  trust it) and the ONLY one for its job (extend or merge, never a second). This holds for every Gorilla project,
  past, current and future; a tool that fails one is a defect, found by a check, not by the owner.

### One system, later

When the items above are measured green, Fieldkit is baked into Gorilla OpenCode as one system.
