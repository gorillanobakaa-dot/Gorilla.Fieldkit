# Where people and AI agents find tools: ready entries for Fieldkit (G16.5, G16.6)

Status: PREPARED, NOTHING SUBMITTED. Research done 2026-12-19. Every submission is one owner yes in the inbox.
No account is created by this job. Every external act uses the owner's existing GitHub identity.

The one line every listing carries (the README claim, checked December 2026 across agent harnesses, local agent
apps and neurodivergent AI add-ons; if someone knows a counter-example, we correct the line):

> Fieldkit: a free, offline AI harness for people with ADHD, autism, dyslexia or bipolar disorder, people with no IT
> background, and people with no money. An AI, large or small, runs its tested tools for you, unseen; a person can
> also take full control from the terminal. It runs on old laptops, with a small local AI or with no AI at all.

Facts used (from this repository): licence AGPL-3.0-or-later, Python 3.11+, Windows and Debian, MCP interface over
stdio (`python -m fieldkit mcp`: tools `discover`, `describe`, `run`, `undo`, `next`, `readiness` and more),
README says 413 tested tools. Repository: the public Fieldkit repository under the owner's GitHub account.

## Part 1. Registries (G16.5)

### Blocker found: the name `fieldkit` on PyPI belongs to someone else

`https://pypi.org/pypi/fieldkit/json` answers: package `fieldkit` 0.34.1 by another author (a different project,
Apache-2.0, "Verified-on-Spark patterns"). Fieldkit's `pyproject.toml` still says `name = "fieldkit"`. A PyPI
upload under that name is impossible. Proposed name: `gorilla-fieldkit` (`https://pypi.org/pypi/gorilla-fieldkit/json`
answered 404, so it looks free on 2026-12-19; NOT verified again at upload time). The command stays `fieldkit`.
Change needed before upload: `name = "gorilla-fieldkit"` in `pyproject.toml`, and a release step that builds a wheel
and sdist (`.github/workflows/release.yml` builds a zip and SHA256SUMS only, no wheel today).
The import package stays `fieldkit`; it would clash on disk with the other project if both were installed:
state this in the PyPI description.

### 1. PyPI (needed first: the MCP registry verifies a PyPI package)

- Rule (MCP registry, package types page): for PyPI the ownership marker is a line `mcp-name: <server-name>` in the
  package README.
- Qualifies: yes after the rename and a wheel build. Missing: rename, wheel in CI, the `mcp-name:` line, an upload
  token (a secret: owner only, never in chat or a file).
- Entry: `pyproject.toml` fields `name`, `version`, `description`, `readme`, `license`, `[project.urls]`
  (Homepage and Source = the repository). Add to the README: `mcp-name: io.github.<owner-login>/fieldkit`
  (the exact login is read from the owner's GitHub identity when Zero runs the step).
- Command after the yes: `python -m build` then `python -m twine upload dist/*` (token from the owner's keystore,
  never printed).

### 2. Official MCP registry (registry.modelcontextprotocol.io)

- Rules (quoted from https://modelcontextprotocol.io/registry/quickstart):
  - "The MCP Registry only hosts metadata, not artifacts": publish the package first.
  - "Because we will be using GitHub-based authentication, `mcpName` **must** start with `io.github.my-username/`."
  - "The Registry limits the `description` field to 100 characters."
  - For PyPI and NuGet the marker is "an `mcp-name: <server-name>` line (or HTML comment) in the package README".
  - The registry is "currently in preview"; resets may occur.
- Qualifies: yes, once PyPI exists. Fieldkit is a stdio server, so `packages` with `transport: stdio` fits.
- Entry file `server.json` (ready; replace `<login>` with the owner's GitHub login and the version at upload time):

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.<login>/fieldkit",
  "description": "Free offline AI harness, 400+ tested tools, for people with ADHD, autism, dyslexia or bipolar.",
  "repository": { "url": "https://github.com/<login>/Gorilla.Fieldkit", "source": "github" },
  "version": "<release version>",
  "packages": [
    {
      "registryType": "pypi",
      "identifier": "gorilla-fieldkit",
      "version": "<release version>",
      "runtimeHint": "uvx",
      "runtimeArguments": [],
      "packageArguments": [ { "type": "positional", "value": "mcp" } ],
      "transport": { "type": "stdio" }
    }
  ]
}
```

  The description is under 100 characters (checked by hand: 97). The exact `packageArguments` must be checked
  with `mcp-publisher validate` first, because the console command is `fieldkit mcp`.
- Commands after the yes: `mcp-publisher validate`, `mcp-publisher login github` (device code: the owner types a code
  once at github.com/login/device; this is the one step only the owner can do), `mcp-publisher publish`.
  Check: `curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.<login>/fieldkit"`.

### 3. winget (Microsoft community repository)

- Rules (quoted from the winget-pkgs CONTRIBUTING.md): manifests "must stay limited to one package version per PR"
  and "should not include non-manifest file changes"; fork, branch, open a Draft pull request; test with
  `winget install --manifest <path>`; a GitHub App runs the validation pipeline. Authoring rules live in
  `doc/Authoring.md` (not read in this pass: read before writing the manifest).
- Qualifies: not yet. winget needs a public installer URL with a hash. Fieldkit publishes a zip and SHA256SUMS, and
  an `install.ps1`; a zip with no installer needs the `portable`/`zip` installer type with nested commands. This is
  a design choice that needs a real test run in Windows Sandbox. Missing: a stable zip URL per release, the
  manifest (three YAML files: version, installer, default locale) and the sandbox test.
- Command after the yes: `wingetcreate new <zip URL>` then `wingetcreate submit` (opens the pull request).

### 4. Scoop

- Rule (Main bucket criteria, Scoop wiki): "reasonably well-known and widely used developer tool (e.g. if it's a
  GitHub project, it should have at least 500 stars and 150 forks)", "a non-GUI tool". Extras: "apps that don't quite
  fit the criteria of the main bucket". Own bucket: "use the BucketTemplate repository ... `Use this template`".
- Qualifies: Main no (stars). Extras unlikely for a new project. A Fieldkit-owned bucket qualifies today and needs
  no one's approval.
- Entry file `bucket/fieldkit.json` in a new repository from the template (the repository is new, so it is the
  owner's yes). Fields: `version`, `description`, `homepage`, `license` (`AGPL-3.0-or-later`), `url` (release zip),
  `hash` (from SHA256SUMS), `bin`, `checkver` (github), `autoupdate`.
- User command afterwards: `scoop bucket add fieldkit https://github.com/<login>/scoop-fieldkit` then
  `scoop install fieldkit`.

### 5. Debian package

- Rules (mentors.debian.net): first an "Intent to package" bug on the WNPP pseudo-package; a source package that
  "complies to the Debian policy at least"; `debian/copyright` is reviewed against the DFSG (AGPL passes); packages
  "must be signed" with GnuPG; upload with `dput` to mentors; find a sponsor (a Debian Developer) through a
  request-for-sponsorship bug; a new package "needs manual approval by ftpmasters to clear the NEW queue".
- Qualifies: licence yes. Not ready: Fieldkit vendors many third-party files and 14+ heavy Python dependencies
  (lxml, aioquic, pefile ...); Debian rules want every dependency packaged in Debian and no bundled copies.
  This is weeks of work with human sponsors, an email address and a GPG key. Not a one-yes item.
- Cheaper step that fits now: publish our own `.deb` in each GitHub release (via `fieldkit emerge`), and leave
  the Debian archive for later. Nothing is filed.

### 6. GitHub Marketplace (checked 2026-12-25)

- Rule (docs.github.com, "Publish in GitHub Marketplace"): it lists GitHub Actions and apps. An action needs a public
  repository with one `action.yml` at its root and a name nobody uses; the owner accepts the Marketplace Developer
  Agreement and has two-factor sign-in on. GitHub does not review it first; it is public at once.
- Qualifies: yes, with `action.yml` at the root (ready, 2026-12-25): the privacy scan as an action for programmers. It
  finds keys, passwords, personal paths and email addresses, marks the lines and never shows the values. Other tools
  can join it later. Proof: `.github/workflows/action-proof.yml` on Windows, Linux and Mac.
- LISTED on 2026-12-25 with v0.12.3, category Security:
  https://github.com/marketplace/actions/gorilla-fieldkit-privacy-scan
- How: tick *Publish this Action to the GitHub Marketplace* on the page of a
  release that holds `action.yml` (v0.12.3 is the first one GitHub accepts: a description must have less than
  125 characters). The Developer Agreement v2.4 was accepted on 2026-12-25 on the owner's order.
- Who sees it: programmers who set up GitHub workflows. The listing leads them to the rest of Fieldkit.

### 7. The plugin stores of Claude, Antigravity and ChatGPT (looked up 2026-12-25)

Two packages are ready: `plugins/gorilla-fieldkit` for Claude (one skill, nothing else: its form refuses every file it
does not know) and `plugins/antigravity/gorilla-fieldkit` (the same skill, and the local server `fieldkit mcp`). They
serve the first two stores: `claude plugin validate --strict` and `agy plugin validate --strict` both pass
(2026-12-25). Sent to Claude's store on 2026-12-25 (its security scan passed; its policy check wants a person's approval, so an
appeal is next). Sent to Antigravity's interest form on 2026-12-25; no answer yet. What
to do and what not to do there: `claude-store.md`. Read from search results, not
from every full page: read the official page again before sending.

| Store | Where | What it asks | Does Fieldkit fit |
|---|---|---|---|
| Claude plugin directory | https://claude.com/docs/directory/publish | public repository, `.claude-plugin/plugin.json`, README, licence, a paid Claude plan, a review by people before the first listing | yes, the package is ready; `fieldkit` must be installed first, and a reviewer may ask about that |
| Antigravity Marketplace | https://antigravity.google/docs/marketplace/ | full `plugin.json`, README, logo, a clean `agy plugin validate`, an interest form (https://forms.gle/2EX5RFYPoJe1UgxR9, linked at the end of that page); the catalogue is chosen by Google | maybe; people can also install it straight from GitHub without the store |
| ChatGPT and Codex plugins | developers.openai.com/plugins/deploy/submission | identity check, test cases, a recording, privacy and terms pages; an MCP server must be on the public internet | only as skills: Fieldkit runs on the person's own computer and has no server on the internet |

Claude's limits, checked against main on 2026-12-25: repository archive under 50 MiB (18), under 10,000 files and folders
(6,066), README of at least 40 words, a licence, three example prompts, a title on each MCP tool, and no copy of a
conversation kept for logging (`FIELDKIT_MCP_LOG=off` in the plugin). Seen in the form itself: a local MCP server is
accepted only from Verified organizations, so the Claude package carries the skill alone and the agent uses the terminal. The form is filled in by a person: an agent may not
press buttons on claude.ai.

The accounts, the agreements and the identity check are the owner's own steps.

### Change since 2026-12-19: winget is now closer

From v0.12.1 each release carries a Windows `setup.exe` with a stable address and its hash in SHA256SUMS, so the
missing installer of section 3 exists. Left: the three manifest files and one test in Windows Sandbox.

## Part 2. Curated lists (G16.6)

Stars and last commit read from the GitHub search API on 2026-12-19. No active "awesome" list for neurodiversity
tools exists (two searches found only unrelated personal sites): the honest place for that audience is the
Neurodiversity subsection of the accessibility list below.

| # | List | Stars | Last commit | How to add |
|---|------|-------|-------------|------------|
| 1 | punkpeye/awesome-mcp-servers | 99,368 | 2026-12-16 | pull request, Glama backlink required |
| 2 | hesreallyhim/awesome-claude-code | 60,339 | 2026-12-19 | web issue form only, by a human |
| 3 | e2b-dev/awesome-ai-agents | 31,398 | 2026-12-05 | pull request or form |
| 4 | rafska/awesome-local-llm | 3,155 | 2026-12-17 | pull request on README.md |
| 5 | lukeslp/awesome-accessibility | 126 | 2026-12-08 | pull request, CC0 contributions |

Not chosen: vince-lam/awesome-local-llms (a generated trending table; entries come by issue and need stars),
appcypher and wong2 awesome-mcp-servers (older, less active), awesome-selfhosted (web services only; its rules page
was not readable in this pass).

### List 1. punkpeye/awesome-mcp-servers

- Rules (CONTRIBUTING.md): "Maintain alphabetical order within each category"; each server on its own line;
  "PRs must include a backlink to your https://glama.ai/mcp/servers MCP server listing" (a README badge is allowed);
  "Backlinks are checked before merging"; public GitHub repository.
- Missing: a Glama listing and its badge in the README (a third service; Glama indexes public repositories
  itself, the owner claims the listing). Needs the registries part first.
- Entry line (category: the closest one, "Developer Tools" or "Other Tools", chosen when the file is read):

```
- [Fieldkit](https://github.com/<login>/Gorilla.Fieldkit) 🐍 🏠 🪟 🐧 - Free offline AI harness: an agent runs its tested tools, unseen, for people with ADHD, autism, dyslexia or bipolar disorder and people with no IT background; works with a small local model or none, and a person can take control from the terminal.
```

  The icon legend (language, local, OS) must be checked against the list's README when the PR is made.

### List 2. hesreallyhim/awesome-claude-code

- Rules (CONTRIBUTING.md): "ALL RECOMMENDATIONS MUST BE MADE USING THE WEB UI ISSUE FORM TEMPLATE"; "Do not open a
  PR"; "It is not possible to submit a resource recommendation using the gh CLI"; "resource recommendations must be
  created by human beings"; the resource must be "at least 14 days old" with active development, or have 100 stars;
  one resource at a time.
- So Zero cannot do this one. It is a form the owner fills in by hand; the text below is for pasting.
- Fields (paste): Name `Fieldkit`; Link the repository; Description:
  `A free offline harness of tested tools, with an MCP interface, built for people with ADHD, autism, dyslexia or bipolar disorder. Claude Code does the work through it, unseen; a person can run the same commands alone, with no model and no network.`

### List 3. e2b-dev/awesome-ai-agents

- Rules (README): "Create a pull request or fill in this form"; keep alphabetical order in the right category;
  frameworks and tools for building agents belong in a separate SDK list, so Fieldkit fits only if framed as an
  assistant harness (open-source section).
- Entry (their format, in the open-source section):

```markdown
## [Fieldkit](https://github.com/<login>/Gorilla.Fieldkit)
A free offline harness: any AI agent does the work through its tested tools, unseen, and a person alone can run them too

<details>

### Category
General purpose, Accessibility

### Description
- Built for people with ADHD, autism, dyslexia or bipolar disorder, and for people with no IT background and no money
- Runs on old laptops, with a small local model or no model at all
- Many tested tools; one MCP server lets any agent find and run them

### Links
- [GitHub](https://github.com/<login>/Gorilla.Fieldkit)

</details>
```

  Their entries also carry a logo image: Fieldkit has no logo file chosen for this; leave it out and say so in the PR.

### List 4. rafska/awesome-local-llm

- Rules (CONTRIBUTING.md): fork, branch, edit `README.md`, clear commit, open a pull request and "describe your
  addition". Format seen: `* [Name](url) - one-line description`.
- Section: Tools > Agent Frameworks or Tools > Model Context Protocol (decide on reading the current file).
- Entry line:

```
* [Fieldkit](https://github.com/<login>/Gorilla.Fieldkit) - Free offline harness of tested tools that any agent works through, built for people with ADHD, autism, dyslexia or bipolar disorder; runs on 2010-era laptops with a small local model or none.
```

### List 5. lukeslp/awesome-accessibility

- Rules (CONTRIBUTING.md): new additions must be "free to use or open source"; "Use sentence case for titles"; "Keep
  entries in alphabetical order within each section"; "Don't add date tags"; no paid-only products; contributions
  are CC0.
- Section: Assistive technology > Neurodiversity. Format: linked name, hyphen, one sentence, cost or licence note.
- Entry line:

```
- [Fieldkit](https://github.com/<login>/Gorilla.Fieldkit) - An AI harness of tested tools that works unseen under an assistant, with result-first screens, plain words and colour themes you choose when you look, for people with ADHD, autism, dyslexia or bipolar disorder; works offline with no account. Open source (AGPL-3.0).
```

## Order and what each yes unlocks

1. Rename on PyPI and build a wheel (code change, a normal PR, no external act).
2. Registries as a set: PyPI upload, MCP registry, Scoop bucket, winget pull request (owner yes 1).
3. Debian archive: not offered now (see above).
4. Each awesome list: one owner yes each, after the repository has the PyPI name and the registry entry.

Zero's commands (after a yes) are the upstream tools named above; no Fieldkit command opens a pull request on another
project, and none is added here.

NOT verified: that the PyPI name `gorilla-fieldkit` stays free; that the winget zip install type passes validation;
the exact category and icon legend of each list at the moment of the pull request.
