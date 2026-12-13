# G8.5: screen sweep of Gorilla OpenCode (2026-12-13)

Captured with `tui_sizes.py` (hidden console, real program, installed build, sizes 80x24, 120x40, 200x50, colour
off: the harness reads characters). Screens: first-run dialog, provider list, connection speed, model picker, chat,
`/help`, `/context`, `/models`, `/settings`, `/mode`, `/usage`, `/sessions`, `/providers`, `/arsenal`, `/connection`,
`/hooks`, `/helpers`, `/find`. Every size produced the full list (16-18 screens).

NOT done in this pass (left as rows below): `--plain` run, the 9 `/context` Details pages (Enter on a category),
diff view, quota block, toasts. The harness cannot open those without a live model turn.

## Findings (each is a row for Gorilla.Opencode; picture = the quoted lines)

| ID | Where | Size | What is wrong | Picture |
|---|---|---|---|---|
| G8.5-1 | first-run "Before we start" | 80x24 | The dialog needs about 30 rows. At 24 rows the title and the first (selected) option scroll off the top; the person sees only the end of the list and cannot tell which row has the cursor. | first lines shown: `the reasoning appears in the conversation instead of only in an export` |
| G8.5-2 | first-run "Before we start", cost list | 80x24, 120x40 | A wrapped bullet continues at column 0 (no hanging indent): `a free tier ... request` / `limits`. The bullets read as running text. | `\| a free tier such as NVIDIA NIM ... hitting request` then `limits` at the left edge |
| G8.5-3 | `/settings` | 80x24 (7 lines), 120x40 (10), 200x50 (9) | The explanation under each option, the one thing the screen exists to show, ends in `...`: `ON: the program automatically summarises the older part and car...`, `(on or off, d...`, `The most the AI may write in one reply. Higher lets it produce ...`. The text is cut, not wrapped; at 80 columns even the "accepts / default" column is cut. | see lines quoted |
| G8.5-4 | notice "coder model ... is not in lmstudio any more" | 80x24, 120x40 | Cut with `...` inside the picker and chat header (`nothing is sent until yo...`). It is the reason the picker is open. | `coder model "local.lmstudio/qwen4-35b-a3b" is not in lmstudio any mo...` |
| G8.5-5 | model picker over "Missing helper" dialog | 120x40 | Two dialogs are open at once (helper install question behind, picker in front). The picker's top border is broken: `╭─────────          ─────────╮`. Keys go to the front one; the install question stays unanswered until the picker is closed. | `\| ╭─────────        ─────────╮` under the `Missing helper` box |
| G8.5-6 | model picker, unusable model | 120x40 | Names the model that is gone as `qwen4-35b-a3b` while the list below offers `Qwen4 35 B (on disk)`: the person cannot tell whether the same model is meant. Show the display name beside the id. | `[lmstudio] Qwen4 35 B  (on disk)` |
| G8.5-7 | `/help` | 80x24, 120x40, 200x50 | Typing `/help` + Enter showed no help screen in any size: only the empty chat. (Either it opens too late for a 2.5 s read or it shows nothing; check by hand once.) | `help` screen = blank chat |
| G8.5-8 | status line | 80x24 | A stray `[x20]` appears below the status line after `/help`. Unexplained number. | `\|  [x20]` under `? help  Tip: /arsenal lists helpe...` |
| G8.5-9 | status line | 80x24, 120x40 | The status text is cut with `...` (`Tip: /arsenal lists helper programs, /settings changes how Gorill...`, `C:\fk-scratch\g85\out11\8...`): the path of the working folder loses its tail, the part that tells folders apart. Cut from the left instead. | |
| G8.5-10 | `/context` | 80x24 | `Auto-summary at 27,852 tokens (85% of this window)  \|  Last summary: n...` cut; the dialog then ends mid-list (`showing 1-10 of 15 lines`) without room for the "Who spends the most" part. | |

## Harness fixes made on the way (local kit, not published)

`local/kits/OpenCodeModelTests/tui_sizes.py` no longer died on the first screen: it presses Enter on the new
"Before we start" dialog (recognised by `space toggle | enter continue`, since the title is off-screen at 80x24),
answers the model picker, closes a stuck picker and answers "Missing helper" with `n` before each command, and
accepts the new `? help` footer as the sign of the chat screen (it waited for `ctrl+?`). The old harness reported
"the chat screen never appeared" at every size.

## Left for the next pass

- `--plain` run; the 9 `/context` Details pages; `/arsenal`, `/hooks`, `/sessions`, `/providers`, `/usage` pictures were
  captured but not read line by line yet (`out11/*.txt` in the job's scratch folder `C:\fk-scratch\g85`).
- Diff view, quota block, toasts (need a model turn).
