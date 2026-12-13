# Self-hosted GitHub runners: threat model (G12.9)

Written before any runner is wired. The switch `enabled` in `fieldkit/github/runners.yaml` stays `false` until this file is
merged and `fk gh runners` passes. Fieldkit is a PUBLIC repository.

## In plain words

A self-hosted runner is one of our own computers (L15, VAIO) that GitHub hands a job to. The job runs whatever the
workflow file says, as a program on that computer. On a public repository, anyone can open a pull request, so
"anyone can ask my computer to run a program". The rule that makes this safe: only pull requests from this same
repository ever reach a self-hosted runner; a pull request from a fork never does.

## Assets (what a runner can reach)

- The owner's files, `state/`, `local/`, tokens in the user profile, the GitHub CLI login, SSH keys, browser profiles.
- The home network and the cable link to the other machine.
- The machine's CPU, disk and uptime (an unattended run of months depends on it).

## Who can run code on the runner

| Actor | Can they? | Control |
|---|---|---|
| The owner and this account's agents | yes, by design | same-repo branches only |
| A fork pull request author | MUST NOT | job `if:` requires head repo == this repo; no `pull_request_target` |
| A contributor with write access | yes (same-repo branch) | none beyond account security; keep collaborators at zero |
| A dependency or action pulled by a workflow | yes, as code in the job | actions pinned by commit; no unpinned download |
| GitHub itself | yes (vendor channel) | treated as adversary: the runner holds no secret, token or login of value |

## Threats and answers

1. Fork PR runs code on L15. Answer: every self-hosted job carries the same-repo condition; `fk gh runners` fails the build
   when a workflow lacks it; the repository setting "require approval for all outside collaborators" stays on.
2. `pull_request_target` or `workflow_run` hands a fork's code a trusted context. Answer: banned for any workflow that
   uses a self-hosted runner; the check fails on it.
3. A job leaves files, processes or credentials for the next job. Answer: a dedicated low-privilege OS user, a fresh
   work folder per job, no token in the profile, jobs started by the runner service only.
4. A job reaches the owner's data. Answer: the runner user cannot read the owner's profile; the checkout is a scratch
   folder (`fieldkit scratch`), nothing is executed from outside it.
5. A job reaches the home network or the other machine. Answer: the runner user has no SSH key and no peer link.
6. A hung job keeps the machine busy for months. Answer: workflow `timeout-minutes` on every self-hosted job; the
   waiter gives up, nothing kills a runner on time alone (LONG HORIZON).
7. The runner is offline and queued jobs wait forever. Answer: jobs that may use a runner fall back to a GitHub-hosted
   label; slow or offline is reported once, never treated as failure.
8. The runner token leaks. Answer: registration tokens are short-lived and never written to the repository; the
   privacy scan runs before every commit.

## Limits (what this does NOT protect against)

- A malicious same-repo branch pushed from a stolen account still runs on the runner. The runner user's low privilege
  is the only barrier then.
- Kernel or runner-agent vulnerabilities; keep the runner agent updated.
- Physical access to the machine.

## Switch

`fieldkit/github/runners.yaml`: `enabled: false`. It may be set to `true` only when `threat_model_ref` names the merged
pull request of this document and every rule above has its guard. `fk gh runners` (alias `fk gh-runners`) checks this
and the workflows; CI runs it as a test.
