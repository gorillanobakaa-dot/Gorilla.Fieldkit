# gorilla-analytics

The local stage of Gorilla.Analytics (`fieldkit analytics`, alias `fk gh-lessons`): it reads failed CI jobs, one JSON
object per line, classifies each on every core and groups them into clusters across repositories. No network, no
tokens, no external crates.

```
gorilla-analytics machine                                  cores, RAM, AVX2 and the batch size, as JSON
gorilla-analytics classify --in JOBS.jsonl --out DIR [--threads N]
```

Build only with `fieldkit emerge run gorilla-analytics`. `fieldkit analytics` uses the program when it is built and the
same rules in Python (`fieldkit/analytics/engine_py.py`) when it is not; both give byte-identical output, and
`tests/golden.jsonl` holds them to the same answers (cargo test and tests/test_analytics.py).

## The input (written by fieldkit/analytics/collect.py)

`repo, run_id, job_id, workflow, job_name, branch, sha, event, pr, created, attempt, conclusion, url,
failed_steps: [str], annotations: [str], excerpt: str, log: ok|gone|skipped|not-needed|per-run-cap`

## The rules

1. Each line is cleaned (ANSI colours and the GitHub timestamp go) and given the best of these kinds, best first:
   `gh-error` (`##[error]` but not "Process completed with exit code"), `pytest-failed`, `go-fail`, `cargo-fail`,
   `compiler`, `panic`, `exception`, `pytest-e`, `generic`. The job's error line is the first line of its best kind.
   With none: the first annotation that is not the generic exit code (`annotation`), else the failed step (`step`),
   else the job name (`job`).
2. Normalized: absolute paths become `<abs>/name`, hex runs of 7+ with a digit and a letter become `<h>`, digit runs
   become `#`; at most 200 bytes.
3. The cluster key is `c-` + FNV-1a 64 of `kind|normalized`, the same number in Rust and Python on every system.

## The shared cache

`~/.fieldkit/gh-cache/` (FIELDKIT_GH_CACHE): `http/<sha1 of URL>.json` holds the ETag and body of each GET, and
`ratelimit.json` the last X-RateLimit headers per resource. Any Fieldkit tool that reads GitHub uses
`fieldkit.analytics.ghclient.Client`, so every tool on a computer paces against the same numbers.
