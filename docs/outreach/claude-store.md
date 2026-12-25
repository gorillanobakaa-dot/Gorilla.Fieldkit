# Put a plugin in Claude's store: what to do, what not to do

For a person, and for any model that helps one. Written 2026-12-25 while Fieldkit's own plugin was being submitted.
The page is https://claude.ai/directory/manage and the form has 6 steps.

**Seen on the real form so far: step 1 (Source) only.** The later steps come from the store's guide. Correct this file
when they have been seen. The plugin is not submitted yet.

## Before the person opens the form

1. Make a folder for this store alone. Ours is `plugins/gorilla-fieldkit`.
2. Put only these in it: `.claude-plugin/plugin.json`, `.claude-plugin/icon.png`, `README.md`, `skills/NAME/SKILL.md`.
3. Run `claude plugin validate plugins/gorilla-fieldkit --strict`.
4. Merge it to the main branch, and wait until it is there.
5. Write every answer of the form in one file, in the order of the form.

## Step 1 of the form

| Field | What to write |
|---|---|
| Repository | `OWNER/REPO` |
| Plugin path | the folder, for example `plugins/gorilla-fieldkit` |
| Branch or tag | leave it empty |

Press **Validate**. Read the small text beside the word *Validation*, for example `main @ 51a1dbf`. It names the version
the store checked. Compare it with the newest commit of main: `git ls-remote origin refs/heads/main`.

- Another commit: the store checked an old version. The result says nothing about the repair.
- The right commit and a red **blocking** line: stop. Repair it in the source, merge, press **Re-validate** once.
- The right commit and only yellow lines: read them. `documentationUrl`, `supportUrl` and `icon` are known and harmless.

## Do and don't

| Don't | Do | What it cost us |
|---|---|---|
| Trust the local check alone: it passed packages the form refused. | Count the form as a check of its own. | Two merged packages refused. |
| Put a local MCP server in the plugin. | Leave it out, unless the maker is a Verified organization. | First refusal. |
| Share one folder with another store. `mcp_config.json`, which Antigravity needs, is refused by Claude. | One folder for each store. | Second refusal. |
| Ask the person to validate a branch before the merge. | Merge first, then ask for one press. | Two attempts still showed `main`, with the old error. |
| Say "validate again" while the repair is not on main. | Say "press nothing, I will tell you". | The person saw the same error again and again. |
| Give the person the whole form at once. | One field or one button for each message. | The form is too much for a tired person, or one with ADHD, dyslexia or autism. |

## Who does what

- **The model:** prepares the folder and the answers, reads the page, and says which one button comes next. In our
  session the browser tool did not let the model click or type on claude.ai. Try once; when it is refused, say so at
  the start and do not look for a way around it.
- **The person:** presses the buttons, checks the contact address, and accepts the terms. A model never accepts terms.
- The draft lives in that one tab. Do not close it and do not open another page in it.
