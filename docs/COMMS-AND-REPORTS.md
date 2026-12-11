# Comms and reports

## In plain words

Every report an AI session writes has a fixed shape, and a program checks it before anyone reads it. A missing
part is a failure, not a style choice. Each job folder carries one file, `README.state.of.the.job.md`, that says
what is done, what is not, and where you can check each item yourself. A session cannot finish (the DONE report,
archive or stop) while that file is stale. Where the shapes come from: `docs/COMMS-AND-REPORTS-SOURCES.md`.

## Commands

One entry point, `fieldkit sitrep`:

```
fieldkit sitrep types                          the five report types, with plain, military and IT names
fieldkit sitrep template --type TYPE --out F   a skeleton (sitrep, brief, order, state, aar); it fails until filled.
                                               Use --out: an agent's `> file` is paged and would cut it
fieldkit sitrep example --type TYPE            a report that passes, to copy from
fieldkit sitrep check FILE [--type TYPE]       exit 0 passes, exit 3 lists every FAIL
fieldkit sitrep state write DIR                verify every item and write DIR/README.state.of.the.job.md
fieldkit sitrep state check DIR                exit 3 when the file is missing, stale or fails the schema
fieldkit sitrep state import DIR               a hand-written state README -> DIR/state.of.the.job.yaml (once)
fieldkit sitrep state list                     every registered job folder: FRESH or STALE
fieldkit sitrep rhythm                         every live station's last sitrep: OK, LATE, MISSING, INCOMPLETE
fieldkit sitrep roundup                        every open desktop session, read from disk (fieldkit roundup sitreps)
```

## The state of the job

The items live in `DIR/state.of.the.job.yaml`:

```yaml
job: the job's name
sitrep: [up to four plain bullets]
next: The next step, one sentence.
items:
  - title: What was to be done
    claim: done                      # what the writer says; shown, never trusted
    paths: ['C:\absolute\path']      # where the owner checks it by hand
    evidence:                        # the program checks these
      - {pr: OWNER/REPO#123}         # merged on GitHub
      - {commit: SHA, repo: 'C:\repo', ref: origin/main}
      - {file: 'C:\some\file'}       # exists
      - {absent: 'C:\old\file'}      # is gone
```

An item is **done** only when all its evidence checks out, **not done** when any piece fails, and **not
verified** when it has no evidence or the evidence cannot be checked here. The file is **stale** when it is older
than 24 hours, or when the items file or any file in the folder changed after it was written.

## Enforcement

- `fieldkit sitrep check` (the DONE report) fails while a job folder bound to the session is stale.
- `archive_session` and `stop_session` are refused for the same reason (`fieldkit/lifecycle/finishgate.py`, one
  gate with a list of reasons; `fieldkit/autopilot/toolrouter.py`).
- A folder is bound to the session that ran `fieldkit sitrep state write` on it.
