# Privacy: what Fieldkit reads, keeps and sends

For the Fieldkit program and for its plugins (Claude, Antigravity). Written 2026-12-25.

**In one line:** Fieldkit works on your computer, and the people who make it receive nothing from it.

## What we receive

Nothing. There is no server of ours, no account, no telemetry, no statistics and no crash report.

## What it reads

- The files and folders that you, or the AI agent you use, give it to work on. They can hold personal data.
- Some tools read the session files that AI programs keep on your computer, for example to count what a session cost.

## What it keeps, and where

All of it stays on your computer:

- a record of tool runs and changes, so that a change can be undone. It can hold names of files and folders, and what
  a tool was asked to do;
- settings, reports and logs of the tools you use, and copies of files that an update replaced.

The places are the `.fieldkit` folder in your home folder, the `gorilla` folder of your user account, and the `state`
folder of Fieldkit. We set no end date: the files stay until you delete them. You can delete them at any time; after
that, the changes they describe can no longer be undone.

## What it sends, and to whom

- **By itself:** it asks GitHub if there is a newer version. No file of yours goes with the question. GitHub sees your
  internet address, as it does for any visit.
- **When you ask for it:** work on GitHub sends what you publish; a search sends your words to a search engine; opening
  a page or a download asks that site for it; a tool for another online service sends that service what the job needs.
  Their own privacy rules apply there.
- **Your AI agent** sees the answers of the tools. An agent that runs online sends them to its maker, under that
  maker's rules.

We sell nothing and share nothing, because we have nothing.

## Children

The plugins are not meant for people under 18.

## Questions, and changes to this page

Write to https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/issues . That page is public: leave out personal
details. Every change to this page is in the public history of the file.
