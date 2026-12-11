# Comms and reports: what the shapes are modeled on

## In plain words

Fieldkit asks every AI session for the same five kinds of report. A program checks each one, so a report never
depends on how one AI happened to be trained. This page names where those shapes come from. You can then read the
originals and judge for yourself.

The sources are military staff manuals. Armies have worked out over many years how a team that cannot see each
other keeps everyone informed. We took the structure only. This is a civilian tool, so every format here is shorter
and plainer than the original, and uses everyday words. No text from these sources is copied into Fieldkit.

The five reports and where they live:

| Report | Plain meaning | Military term | IT term | Checked by |
|---|---|---|---|---|
| Situation report | where the job stands now | SITREP | status report | `fieldkit sitrep check FILE` |
| Coordination brief | who does what next, on one page | operations / coordination brief | stand-up notes | `fieldkit sitrep check FILE --type brief` |
| Job order | the brief a side session starts from | WARNO / OPORD (five-paragraph order) | task brief, ticket | `fieldkit sitrep check FILE --type order` |
| State of the job | one file per job folder: done, not done, not verified | running estimate | project status README | `fieldkit sitrep state write DIR` |
| After-action review | what we planned, what happened, why, keep, change | AAR | retrospective (blameless) | `fieldkit sitrep check FILE --type aar` |

The schema of all five is one file: `fieldkit/reports/schema.yaml`. How to use them: `docs/COMMS-AND-REPORTS.md`.

## The sources

Every link below goes to the publisher's own copy where one exists. The PDFs are not committed to this repository.

### FM 6-0, Commander and Staff Organization and Operations

- Number and date: FM 6-0, 16 May 2022.
- Publisher: Headquarters, Department of the Army (Army Publishing Directorate). A US government work, approved
  for public release, distribution unlimited.
- Official copy: <https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN35404-FM_6-0-000-WEB-1.pdf>
- What it shaped: the coordination brief (the kinds of briefing and what each must contain), the job order (the
  five-paragraph order: situation, mission, execution, support, command and signal), the running estimate behind
  the state of the job, and staff reporting in general.
- How we simplified it: the five paragraphs became eight short headings in plain words (Situation, Mission, Intent,
  Tasks, Limits, Done when, Support, Reporting). "Done when" is our addition: a civilian job needs an explicit
  finish line. The running estimate became a table of items, each with a status, a path and its evidence.

### ATP 6-0.5, Command Post Organization and Operations

- Number and date: ATP 6-0.5, 1 March 2017.
- Publisher: Headquarters, Department of the Army. A US government work, approved for public release.
- Official copy: <https://armypubs.army.mil/epubs/DR_pubs/DR_a/pdf/web/ATP%206-0_5%20(final).pdf>
  (record: <https://armypubs.army.mil/ProductMaps/PubForm/Details.aspx?PUB_ID=1001833>). FM 6-0 (2022) now covers
  much of the same ground; check its status on the Army Publishing Directorate site.
- What it shaped: the battle rhythm (a fixed, repeating schedule of reports) and the idea that reporting is a
  workflow with owners, not a favor.
- How we simplified it: one interval for every station (`rhythm.interval_min` in the schema, 30 minutes) through
  the existing roll call; a station that is late, missing or incomplete is a finding (`fieldkit sitrep rhythm`).

### FM 7-0, Training

- Number and date: FM 7-0, 14 June 2021.
- Publisher: Headquarters, Department of the Army. A US government work.
- Official record: <https://armypubs.army.mil/ProductMaps/PubForm/Details.aspx?PUB_ID=1022335>
- What it shaped: the after-action review as a routine, honest look back that is about the work, not about blame.
- How we simplified it: six headings (What was planned, What happened, Why it happened, Sustain, Improve, Actions),
  and every action names who does it.

### TC 25-20, A Leader's Guide to After-Action Reviews

- Number and date: TC 25-20, 30 September 1993.
- Publisher: Headquarters, Department of the Army. A US government work, approved for public release,
  distribution unlimited (stated on its cover).
- Official copy: none found on the Army Publishing Directorate site; the guide is old and its content now sits in
  FM 7-0. Cited by number only.
- What it shaped: the four questions of an after-action review (what was supposed to happen, what happened, why,
  what to do about it) and the "sustain and improve" split.
- How we simplified it: no facilitator, no formal meeting; the review is a short checked file.

### ACP 125(G), Communications Instructions: Radiotelephone Procedures

- Number and date: ACP 125(G), 28 November 2016.
- Publisher: the Combined Communications-Electronics Board (CCEB: Australia, Canada, New Zealand, the United
  Kingdom and the United States). The publication says it is unclassified.
- Official copy: none found on a CCEB site. A general description is at
  <https://en.wikipedia.org/wiki/ACP_125>. We link no copy and quote nothing from it.
- What it shaped: disciplined net traffic: a fixed format for a check-in, short messages, an acknowledgment, and
  a roll call answered in a fixed order.
- How we simplified it: no procedure words or call signs. A station's check-in is one line per field (the `net`
  fields of the schema: job, state, branch, waiting on, not verified, shared ground, and the four parts started,
  done, now, left), at most 300 characters each.

### AFC Pamphlet 71-20-9, Army Futures Command Concept for Command and Control 2028

- Number and date: AFC Pamphlet 71-20-9, approved 14 July 2021 (an October 2021 edition is also published).
- Publisher: US Army Futures Command. A US government work, published on army.mil.
- Official page: <https://www.army.mil/article/248583/army_futures_command_concept_for_command_and_control_2028_pursuing_decision_dominance>
- What it shaped: the aim of the whole harness: shared understanding across stations that cannot see each other,
  so decisions are made on current, checked facts.
- How we simplified it: we took the aim only. Nothing from its technical concepts is used.

## The reader rules

Every report also passes the reader rules of `fieldkit sitrep` (short sentences, no idioms, no abbreviations, no
italics), written for a reader with ADHD, dyslexia or autism. Their sources are listed in
`fieldkit/sitrep/__init__.py`.
