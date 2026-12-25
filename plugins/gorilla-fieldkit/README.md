# Gorilla Fieldkit

A free toolbox of tested tools that your AI agent runs instead of guessing. The result comes first, in plain words,
then one next step. It is made for people with ADHD, autism, dyslexia or bipolar disorder, for people with no IT
background, and for old laptops.

## Before you use it

Install Fieldkit first; this plugin only connects your agent to it. Download the installer for Windows, Mac or Debian
and Ubuntu from the [releases page](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases/latest) and open it with a double click. The installers are not
signed, so Windows or Mac may warn that they do not know the program; each release lists the files' checksums.

## What the plugin does

- Starts `fieldkit mcp` on your own computer. It talks to your agent through standard input and output and opens no
  network port.
- Gives the agent one skill, `fieldkit`: find the right tool, read its manual, run it, check the result.

## What it sends and changes

- No telemetry, no account and no key. The plugin itself fetches nothing; Fieldkit, the program you
  installed, looks on GitHub for its own new versions.
- A tool that uses the network runs only when the call says so.
- A change that cannot be undone is refused here: a person approves it in a terminal.

## What it cannot do yet

It does not run on phones, and it cannot run inside a web chat: Fieldkit lives on your computer.

Licence: AGPL-3.0-or-later. Source and help: https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit
