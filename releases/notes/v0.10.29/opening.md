## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version `v0.10.29` hardens the release pipeline against transient GitHub delays and false rejections by allowing detached `origin/main` checkouts, treating `skipped` and `neutral` CI checks as green alongside `success`, and retrying draft confirmation after release creation.

## Should you download it?

Download it if you publish releases with `fieldkit ship release` or `fieldkit ship gh-release` and want releases to succeed without manual retries when running from a detached `origin/main` checkout, when a workflow marks an optional check `skipped` or `neutral`, or when GitHub takes a few seconds to index a newly created draft release.

## Why this matters

Previously, `fieldkit ship release` rejected detached `origin/main` checkouts and any check run with `skipped` or `neutral` conclusion, while `_promote_draft()` checked `gh.release(tag)` only once immediately after `gh release create --draft` and failed under GitHub eventual consistency. Version `v0.10.29` fixes all three checks.
