# Gorilla OpenCode v0.1.173: draft, the changes named by the release list

Main holds many more commits since v0.1.172; extend this from the merged pull requests at tag time.

- owner window: WT profile Cascadia Mono 22 normal weight, bold only for system lines, live tok/s meter, missing model said once, no waiting line after the answer, slow-model hint, dev builds never install over a release (pull request 221).
- first request fits the token limit on a real Fieldkit install: harness block one short line each, shorter shell description, budget test run on a CI baseline and a full-machine fixture (pull request 222).
- first request fits its token limit on a real Fieldkit install (pull request 222).
- tool list cost is constant (pull request 223).
- first request at most 800 tokens: lean schemas for shell/edit/view/tool_search, system prompt and environment block cut, not-loaded list names only, `/context` shows "tools: N available, M loaded, X tokens"; gate 800; measured 725 tokens locally (CI log is authoritative), was ~3,170 after 223 (pull request 224).
- first request 725 tokens: gate 800 in CI, fixture with all of Fieldkit 1,419 tools on 10 servers (pull request 224).
- no text lost on resize, live token meter (shortcut -p and ClearType NOT in it: moved to install-profile-first) (pull request 227).
- no off-topic Fieldkit hints, real first request at or under 800 tokens with the user's rules, stable prefix for local cache (pull request 226).
- install writes the WT font-22 profile before it creates the shortcut (pull request 228).
- G0.3/G0.4: stale worktrees flagged, one version source stamped by emerge, no release from a dirty tree (pull request 229).
- pull requests get the required "build" check, so they can merge again (pull request 254).
- /context and live meter in plain words, arsenal tool and install offer, /fieldkit, last problems in exports (pull request 230, 240, 246, 248, 250).
