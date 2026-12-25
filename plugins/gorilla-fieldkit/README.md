# Gorilla Fieldkit

A free toolbox of tested tools that your AI agent runs instead of guessing. The result comes first, in plain words,
then one next step. It is made for people with ADHD, autism, dyslexia or bipolar disorder, for people with no IT
background, and for old laptops.

## Before you use it

Install Fieldkit first; this plugin only connects your agent to it. Download the installer for Windows, Mac or Debian
and Ubuntu from the [releases page](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases/latest) and open it with a double click. The installers are not
signed, so Windows or Mac may warn that they do not know the program; each release lists the files' checksums.

## What the plugin does

- In Claude the agent runs the `fk` and `fieldkit` commands in the terminal, and Claude asks you first as your settings
  say. The plugin starts nothing by itself.
- In Antigravity it also starts `fieldkit mcp` on your own computer. That talks to your agent through standard input and
  output and opens no network port.
- Gives the agent one skill, `fieldkit`: find the right tool, read its manual, run it, check the result.

## Three things to ask

- "Find what takes the space on my disk, in plain words."
- "Check this folder for passwords and personal details before I publish it."
- "Which Fieldkit tool does this job?"

## What it sends, keeps and changes

- No telemetry, no account and no key. The plugin itself fetches nothing; Fieldkit, the program you
  installed, looks on GitHub for its own new versions.
- Nobody who made Fieldkit receives anything: there is no server of ours. Your AI agent sees the answers of the tools,
  and what it does with them follows its own privacy rules.
- Fieldkit 0.12.3 and older keep a log of the calls and answers of `fieldkit mcp`, only on your computer, in the folder
  `state/recorder`. The Antigravity package turns that log off from the next version on. You can delete the folder at any time.
- Fieldkit keeps a short record of each tool run on your computer, so that a change can be undone.
- A tool that uses the network runs only when the call says so.
- A change that cannot be undone is refused here: a person approves it in a terminal.

## When something goes wrong

- The agent says `fieldkit` is missing: install Fieldkit, then open your agent again.
- The tools do not appear: run `fieldkit --version` in a terminal. A number means that Fieldkit works; then restart the
  agent.
- Anything else, also a security problem: write to
  https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/issues . That page is public, so for a security problem write
  only that you found one, without the details.

## What it cannot do yet

It does not run on phones, and it cannot run inside a web chat: Fieldkit lives on your computer.

Licence: AGPL-3.0-or-later. Source and help: https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit
