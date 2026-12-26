# Space guard: design (not built yet)

Status: design only. It is built and proven in this folder first, and merged into Fieldkit only after that.

## The problem

AI agents that run unattended for months, many at once, write data all the time: session transcripts, tool calls, voice recordings, scratch work, build trees, worktrees, and media (a person editing 100 GB of video). Even a 6-10 TB disk can fill in days. Nothing warns the agents. An agent that fills the disk takes the computer down with it.

Proof from this laptop (2026-12-12): one harness job kept two Firefox build trees, 133 GB, in `state/build-harness/leakgate`. Nothing reported it.

## Rules

1. **Seeing and moving are separate.** Measuring and listing always cover everything, running tools included. A running tool only limits what may move, and only item by item (touched lately, or a session still open in its app).
2. **Who made it.** Every big folder gets a producer: a tool, a session, a job, a build, a worktree, a recording, a video.
3. **Growth, not only size.** The guard records each producer's size over time and gives a growth rate per hour.
4. **Forecast.** Free space divided by the total growth rate gives the time until the disk is full, for example "full in 9 h at this rate".
5. **Agents can read it.** `ai-space --json` returns free space, growth, time to full and the top producers. A hook gives it to every agent session, so an agent knows when it is filling the disk.
6. **Fail-safe, like the fan.** Below a floor (default: 10% free or 24 h to full), new jobs that produce data pause, and the owner and Zero are told. Nothing is deleted or killed, and nothing acts on time alone. Work resumes by itself once there is room again.
7. **Retention is data.** Each producer gets a YAML rule. Examples:
   - keep the last 2 builds;
   - compress transcripts older than 30 days;
   - a worktree goes only when its work is proven merged on GitHub;
   - media and voice recordings are only reported, never moved without a YES.
8. **Scale.** A full walk is impossible at terabyte or petabyte scale. The guard reads what the system already records about changes:
   - on Windows, the change journal (USN);
   - on Linux, file-change notices (fanotify/inotify);
   - on macOS, FSEvents;
   - as a fallback, folder-size counters with incremental re-walks.

## What it reuses from this tool

The map (who owns which folder), the catalog of AI places, and the safety engine: git, logins, links, open sessions and in-use items. Also the Recycle Bin and Trash path, the menu, and the 7 languages.

## Done means

- It runs on Windows, Linux and macOS, and a person can read every screen.
- A test fills a scratch disk and proves the pause and the resume.
- Then it is merged into Fieldkit, with a card, a plain-language rationale, CI tests, and the six conditions of `docs/INTEGRATION.md`.
