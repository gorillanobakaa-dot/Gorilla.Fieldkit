# 2026-12-20: one repair locked every Claude session for 43 minutes

**In one line:** Fieldkit told a repair session to work inside the copy that all guards run from; it switched that copy
to an old branch, the guard file was gone, and the owner could not even open a new session.

**Like this:** a locksmith was sent to fix one door, used the building's master key cabinet as a workbench, and carried
the cabinet away. No door opened, also not the one to call for help.

## Step by step (UTC)

| Time | What happened |
|---|---|
| 15:13 | The release build of Gorilla OpenCode 0.1.188 starts. |
| 15:50 | All packages are built. The last stage, `align`, installs the published version. Nothing is published yet, so it fails. It could not pass. |
| 15:52 | `fieldkit emerge` starts a model to repair it, with this order: commit on `fix/emerge-gorilla-opencode-align`, "in the checkout that is already open there", `Fieldkit-installed`, and "never make a side worktree". |
| 15:52:46 | Git says the branch already exists. It is an old one, 5,639 commits behind main. |
| 15:53:57 | The session commits its fix on the detached live copy. |
| 15:56:29 | It tries the checkout together with a cherry-pick that switches git's own hooks off (`core.hooksPath=/dev/null`). A hard-line hook refuses that; it sends the checkout alone. |
| 15:56:35 | It checks out the old branch. `fieldkit/hookd/client.py` does not exist there. |
| 15:56:39 | Its cherry-pick conflicts. From now on every hook fails, so it cannot undo its own step. |
| 15:57 to 16:39 | Every tool call and every message of the owner, in every Claude session, old or new, is refused. |
| 16:39 | Another agent (Antigravity), whose hooks do not use that file, puts the copy back on main. |

## Why: five faults in a row

1. **The order was wrong.** Since 2026-11-10 (bb8c8c4aa) the repair order named the open checkout and forbade a worktree.
   That was written to stop repairs from getting lost, and it contradicts the owner's rule of 2026-10-29.
2. **The guard had a hole.** The owner asked on 2026-10-29 for a guard after the same kind of accident (9e4c1a165). It
   covered the main checkout and called every linked worktree "always free". The live copy is a linked worktree.
3. **The branch name was fixed** per project and stage (since 2026-10-26, 6f49a8c02), so an old branch could be picked up.
4. **A missing file meant "refused".** Python ends with code 2 when its script is missing. Claude Code reads 2 from a hook
   as "block". So a missing guard also blocked the owner's own messages.
5. **A failure that was no defect started a model.** `align` cannot pass before the release is public.

## Who is responsible

The harness, first: the order, the hole and the fixed name were in its code, written by agents and merged with green tests.
The repair session, second: it checked out a branch without looking how old it was. Intent cannot be shown from the logs.
By the owner's definition (harm whatever the intent, a known mistake that returns) this is sabotage.

## What stops it now, for every project

| Fault | Repair | Test that fails without it |
|---|---|---|
| Wrong order | `fieldkit/emerge/runner.py`: a repair of the live copy gets its own worktree; a repair that moves the live copy is refused | `tests/test_emerge.py` (runs over every recipe) |
| Hole in the guard | `fieldkit/zero/checkout_guard.py`: the live copy is refused to everyone, Zero included | `tests/test_checkout_guard.py` |
| Fixed name | `free_branch`: a name that exists is never used again | `tests/test_emerge.py` |
| Missing file = refused | `rust/gorilla-hook`: the main checkout's hook takes over; with none, tools stay refused and the owner's message passes | `tests/test_hook_rust_parity.py` |
| Copy left on a branch | `fieldkit installed sync` puts a clean copy back on main by itself; the branch keeps its commits | `tests/test_installed.py` |
| `align` before the release | `fix: false` in the recipe; the cookbook says it is expected | none |

## What is not covered

- A program that runs git itself (not through an agent's shell) is not seen by the guard.
- The hooks after a tool call and at the end of a turn still start Python directly. With the file gone they can repeat a
  turn's end; they do not block the owner's messages.
- A live copy with a half-finished cherry-pick is not moved by itself: that needs `git cherry-pick --abort` first.
