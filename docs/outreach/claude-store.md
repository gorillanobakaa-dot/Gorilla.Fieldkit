# Put a plugin in Claude's store: what to do, what not to do

For a person, and for any model that helps one. Written 2026-12-25 while Fieldkit's own plugin was being submitted.
The page is https://claude.ai/directory/manage and the form has 6 steps.

**All 6 steps were seen on the real form.** Fieldkit's plugin was sent on 2026-12-25, and the store's security scan
started at once. The answer came in 2 minutes: the security scan **passed**, and an automatic policy check refused the
version ("Needs a person's approval"). It names no line. It lists examples, such as a plugin that runs a little-known
package; ours needs the Fieldkit program, so that is our reading, not the store's words.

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

## Steps 2, 3 and 4 of the form

- **2, Content:** it shows what people will install. Nothing to fill in. Press **Next**.
- **3, Listing:** it reads the name, the text and the links from `plugin.json`. Nothing to fill in. Press **Next**. **Stop
  when the privacy policy says "Not set":** step 5 makes the person confirm that policy. Set `privacyPolicyUrl` first.
- **4, Data handling:** four questions. The answers for Fieldkit, and why:

| Question | Answer | Why |
|---|---|---|
| Does the plugin read or store personal data? | Reads and stores | It reads the files the person asks for, and keeps a record of each run on the person's own computer. |
| Does any skill send data to another service? | Yes, listed in README | Work on GitHub and a web search send data, when the person asks. |
| How long does your service retain data? | Not retained | There is no server of ours. |
| Is it intended for users under 18? | No | |

Take the answer that says more, not the one that looks better, and check that the README says the same.

## Step 5 of the form: Compliance

A contact address and four statements, all the person's own. The model explains them and ticks none:

1. The terms and the policy. In short: the maker answers for claims about the plugin, Anthropic may show its name and
   logo, may remove it at any time, and may change the terms; the maker must take reports of security problems.
2. The privacy policy is accurate. There must be one: ours is `docs/PRIVACY.md`.
3. No stolen passwords, and no code run outside its declared servers. Our plugin holds only text; the agent runs the
   Fieldkit program that the person installed. The README says so.
4. Anthropic may write to the address.

## Step 6 of the form: Review and submit

One page shows every answer. The model reads it and compares the commit with main; the person presses
**Submit for review**. Then the page https://claude.ai/directory/manage shows the plugin and its state. The order is:
the store's scan, approval, and then one more button for the person, **Publish**. The scan can hold or refuse it.

## When the store says "Needs a person's approval"

- The person can appeal **once** for each decision: the plugin's page, tab **Review**, **Appeal this decision**. The text
  is ready: `claude-store-appeal.md`.
- Appeal before any change to the plugin's folder: a new version can close the appeal. Merge nothing under
  `plugins/gorilla-fieldkit` until the answer comes.
- A plugin that needs a separate program should expect this check. Write the appeal before the form.

## Do and don't

| Don't | Do | What it cost us |
|---|---|---|
| Trust the local check alone: it passed packages the form refused. | Count the form as a check of its own. | Two merged packages refused. |
| Put a local MCP server in the plugin. | Leave it out, unless the maker is a Verified organization. | First refusal. |
| Share one folder with another store. `mcp_config.json`, which Antigravity needs, is refused by Claude. | One folder for each store. | Second refusal. |
| Ask the person to validate a branch before the merge. | Merge first, then ask for one press. | Two attempts still showed `main`, with the old error. |
| Pass "Not set" for the privacy policy because the form offers Next. | Write the page before the form. | Step 5 asked the person to confirm a page that did not exist. |
| Say "validate again" while the repair is not on main. | Say "press nothing, I will tell you". | The person saw the same error again and again. |
| Give the person the whole form at once. | One field or one button for each message. | The form is too much for a tired person, or one with ADHD, dyslexia or autism. |

## Who does what

- **The model:** prepares the folder and the answers, reads the page, and says which one button comes next. In our
  session the browser tool did not let the model click or type on claude.ai. Try once; when it is refused, say so at
  the start and do not look for a way around it.
- **The person:** presses the buttons, checks the contact address, and accepts the terms. A model never accepts terms.
- The draft lives in that one tab. Do not close it and do not open another page in it.
