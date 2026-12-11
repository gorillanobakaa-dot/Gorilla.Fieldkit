# The Fieldkit philosophy

> The gorilla does not ask permission to use its full strength.
> Neither should any human being when seeking knowledge.

## The short version

Fieldkit exists for three things: **total transparency**, **helping people understand**, and **uncaging people's
intellect**.

If you read only one rule, read this one: **if a person cannot understand it, it is not finished.**

## The cage

A gorilla in a cage is not short of strength or intelligence. It is limited by the structure around it. Open the cage
and the animal does not become more capable. It already was. What changes is what it can do with itself.

Most people are caged in the same way. They are not short of intelligence or curiosity. The bars are the jargon, the
assumed experience, and the habit of saying "if you do not know this already, you probably should not be here".

Open source gave the world the recipe. It often forgot to teach people how to cook. A page that starts with a terminal
command is open in theory and a closed door in practice.

So this is not only about software. It is about who gets to understand.

## Three truths

**1. Capability is only the beginning.**
Making a machine or a model do more matters. It is the smaller part of the work. The larger part is making what it
does understandable to every person it affects.

**2. Transparency must be legible, not merely visible.**
Publishing the code makes it visible. That is not enough. A person with no technical background must be able to
understand *what* a thing does, *why* it was built that way and *what it may mean for them*. If they cannot read it,
it is not truly open.

**3. The explanation is the product.**
Explaining is not something done after the work. It is part of what is being built. A feature without its explanation
is a feature that is not done.

## What that means in Fieldkit

Each point below is a rule, and most have a program behind them. Where nothing enforces one yet, it still holds.

### Two explanations, written together

Every piece of work is explained twice, and both versions are complete and honest.

- **For a person:** plain words. What it does for you, or to you. What it cannot do. What it protects against. A
  comparison from everyday life.
- **For a developer:** how it works, why it was designed that way, what it depends on and where it fails.

Neither reader has to trust a summary made for the other.

How Fieldkit does it:

- Every tool card has a short "why" file (`fieldkit/desk/rationale/<card>.yaml`): the problem, an everyday
  comparison with the technical term, what it protects against and its limits.
- `fieldkit explain TOOL` shows it.
- A release page carries the plain-language document in full, **before** the developer one
  (`fieldkit release-page compose`, rule 0 in `AGENTS.md`).

### Everything on screen says what it is

Every window, report and message says, in plain words:

1. **what it is**;
2. **who started it**;
3. **why**;
4. **how to stop it**.

An id or a code on its own is a defect.

A real example, 2026-12-11. A job window was open on the owner's computer and nothing on it said what it was doing.
To find out, the owner had to take a screenshot and wake Zero, the coordinating session. That cost about 1 million
tokens. One plain sentence on the window would have cost almost nothing.

### No homework for the user

A person is never a step in the pipeline. They are never asked, in a chat, to find, copy and run a command to keep
the system alive.

What truly needs the owner (a signature, a hard line) goes into one list, the inbox, and Zero brings it to them. The
rest of the work carries on. [docs/VISION.md](docs/VISION.md) tells the real story of the day a session got this
wrong, and why it matters with 10 or 10,000 computers that nobody is watching.

### Easy to follow, also in a second language

Many readers are not native English speakers, and many are here to learn.

- Use plain words and short sentences.
- Put the result first.
- When a technical term is needed, explain it where it first appears.
- Keep the words a user sees in tables of text that can be translated, not buried inside the code.

### Tokens are money, and money is a barrier

A token is the unit an AI service charges for, roughly part of a word. Send only what is needed to answer the
question, and read what is already on disk instead of waking a session to ask for its status. Waste here is not just
untidy: it decides who can afford to use the tool at all.

When something is cut or summarized to save space, say that it was, and how much.

### Nothing benefits from being hidden

Reviewers, human or automated, are part of the audience. The technical details are there to be checked, and the
intent and the consequences are written in plain language. If a system cannot be explained to someone who does not
already know how it works, that is a warning about the system, not about the reader.

Being open about the **system** is not the same as exposing **people**. Names, addresses, private files, keys and
machine details stay private. Those rules protect the owner and every user, not the system. Run
`fieldkit privacy scan` before anything is published.

### Honest about what is not known

Say what was checked and how. Say what was **not** verified. A claim of privacy or security is made true and proven,
never quietly deleted.

## For agents: read before any change

You may be a large model or a small one, from any provider. Ask these before you change anything.

| Question | If the answer is wrong |
|---|---|
| Can a person with no IT background understand it? | Rewrite it in plain words. |
| Does it explain itself: what, who started it, why, how to stop it? | Add the missing part. An id alone is not an answer. |
| Does it hand the user homework? | Do it in the program, or send it to the inbox and Zero. |
| Does it waste tokens? | Send less. Read from disk. Do not wake anyone for a status. |
| Is its explanation written, in both versions? | The work is not done yet. |
| Does it hide anything that should be open, or open anything that should be private? | Fix it before it leaves this computer. |

Then check the change against:

- the five tests in [docs/VISION.md](docs/VISION.md);
- the rules every agent follows in [rules/CORE.md](rules/CORE.md).

## What every Gorilla project shares

Every Gorilla project has a `PHILOSOPHY.md` at its root: this core, plus a section about that project only.
`fieldkit cookbook check` fails when a registered project repository does not have the file. It checks that the file
is there, not that its words are right: a person or a reviewer still has to read them.

---

*Share this freely. Its purpose is that nobody has to explain the same ideas again.*
