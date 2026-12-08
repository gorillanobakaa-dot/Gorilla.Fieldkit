//! The files of a finished run: one for a person, one for a developer, the rest for programs. Everything here is put
//! together from the stages, so nothing in a report was written by a model, and the same stages give the same bytes.

use std::fs;
use std::path::Path;

use crate::js;
use crate::json::Json;
use crate::run::{count, priority, sha256};

/// What to do about a finding. The audit only says it; it never does it.
fn step(rule: &str) -> &'static str {
    match rule {
        "conflict" => "Open the files with a conflict, choose what stays, then commit.",
        "unfinished-operation" => "Finish the merge, rebase or cherry-pick, or abort it.",
        "uncommitted" => "Look at the changes and commit them on a branch.",
        "tool-logs" => "Look once: commit what is work, and put the rest in .gitignore.",
        "untracked" => "Add the files to Git, or to .gitignore if they are not work.",
        "commit-without-branch" => "Make a branch at this commit, or Git can delete it later.",
        "stash" => "Look at the stash and put it on a branch if it is still needed.",
        "no-remote" => "Keep a copy somewhere else: a remote repository or a bundle.",
        "unpublished" => "Push the branch, or write down why it stays here.",
        "merged-branch" => "Compare the branch with the main branch, then remove it if nothing is missing.",
        "diverged" => "Fetch, compare both sides, then merge. Do not force a push.",
        "failed-pull-request" | "failed-check" => "Read the failed check and repair it.",
        "no-check" => "Push the commit so that the checks run, or run the tests.",
        "conflict-marker" => "Remove the marker and choose what stays.",
        "possible-secret" => "Look at the line. If the secret is real, replace it where it was made, then remove it here.",
        "left-to-do" => "Read the lines and finish them, or write them in the plan.",
        "not-built-in" => "Do what the Fieldkit check says in the evidence.",
        "missing-dependency" => "Bring back the folder, or correct the path.",
        "claimed-but-absent" => "Look for the work. If it is not there, take away the tick and do it.",
        "not-started" | "part-done" => "Do the work, or correct the name in the plan.",
        "review-tool" => "Look at the line: a review tool names it, and it can be wrong.",
        _ => "Look at the evidence.",
    }
}

fn ndjson(rows: &[Json]) -> String {
    rows.iter().map(|r| r.dump() + "\n").collect()
}

/// Text from a document or a path inside Markdown: one line, and nothing in it is a link, a tag or a table.
fn plain(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        match c {
            '\n' | '\r' | '\t' => out.push(' '),
            '<' => out.push_str("&lt;"),
            '[' | ']' | '|' | '*' | '`' => out.extend(['\\', c]),
            c => out.push(c),
        }
    }
    out
}

const LEVELS: [&str; 4] =
    ["P0: do this first", "P1: work can be lost, or something is broken", "P2: not finished", "P3: look when there is time"];

/// What was not checked, one line for each stage that did not finish all its work.
pub fn missed(stages: &[Json]) -> Vec<String> {
    let short = stages.iter().filter(|s| !["done", "not-applicable"].contains(&s.get("status").s()));
    short.map(|s| format!("{}: {}", s.get("name").s(), s.get("reason").s())).collect()
}

const LINES: usize = 20;
const EXAMPLES: usize = 3;

/// The findings as a person reads them: the same rule at the same priority is one entry with its count.
fn causes(findings: &[Json]) -> String {
    let mut groups: Vec<(usize, &str, Vec<&Json>)> = Vec::new();
    for f in findings {
        let (level, rule) = (priority(f), f.get("rule").s());
        match groups.iter_mut().find(|g| g.0 == level && g.1 == rule) {
            Some(group) => group.2.push(f),
            None => groups.push((level, rule, vec![f])),
        }
    }
    groups.sort_by_key(|g| g.0);
    let mut s = String::new();
    let mut heading = LEVELS.len();
    for (level, rule, rows) in groups.iter().take(LINES) {
        if *level != heading {
            heading = *level;
            let all = findings.iter().filter(|f| priority(f) == heading).count();
            s += &format!("\n## {} ({all})\n\n", LEVELS.get(heading).copied().unwrap_or("Other"));
        }
        let one = |f: &Json| format!("{}: {}", plain(f.get("project").s()), plain(f.get("what").s()));
        if let [f] = rows.as_slice() {
            s += &format!("- **{}**\n  - Where: {}\n  - Do: {}\n", one(f), plain(f.get("evidence").s()), step(rule));
            continue;
        }
        s += &format!("- **{} of the same kind ({rule})**\n  - Do: {}\n", rows.len(), step(rule));
        for f in rows.iter().take(EXAMPLES) {
            s += &format!("  - {} (where: {})\n", one(f), plain(f.get("evidence").s()));
        }
        if rows.len() > EXAMPLES {
            s += &format!("  - and {} more, in audit-technical.md\n", rows.len() - EXAMPLES);
        }
    }
    let rest: usize = groups.iter().skip(LINES).map(|g| g.2.len()).sum();
    if rest > 0 {
        s += &format!("\n{rest} more findings of {} other kinds are in audit-technical.md.\n", groups.len() - LINES);
    }
    s.push('\n');
    s
}

fn human(stages: &[Json], findings: &[Json]) -> String {
    let counts = count(findings);
    let scope = stages[0].get("data");
    let mut s = format!("# Audit of {}\n\n", plain(scope.get("path").s()));
    s += &match findings.len() {
        0 => "**Nothing to repair was found in what was checked.**\n\n".to_string(),
        n => format!("**{n} things to look at.** {} are urgent (P0 and P1).\n\n", counts[0] + counts[1]),
    };
    s += &format!(
        "- Files: {}\n- Repositories: {}\n- From: {}\n- AI models used: none\n- Tests run by this audit: none\n\n",
        stages[1].at("data.files").dump(), stages[2].at("data.repositories").arr().len(), scope.get("first_day").s()
    );
    s += &causes(findings);
    let people = stages[10].at("data.needs_a_person").arr().len();
    let missed = missed(stages);
    if !missed.is_empty() || people > 0 {
        s += "## Not checked\n\nThis is not a pass. Nobody knows yet.\n\n";
        s.extend(missed.iter().map(|m| format!("- {}\n", plain(m))));
        if people > 0 {
            s += &format!("- {people} lines in the plans name no code, so a person must check them (requirements.ndjson).\n");
        }
    }
    s += &left_out_section(stages);
    s
}

fn technical(stages: &[Json], findings: &[Json]) -> String {
    let mut s = String::from("# Audit: technical report\n\nMade from the stage records only. Model calls: 0.\n\n## Stages\n\n");
    s += "| Stage | Status | Findings | Reason | SHA-256 of the record |\n|-|-|-|-|-|\n";
    for stage in stages {
        s += &format!(
            "| {} | {} | {} | {} | {} |\n", stage.get("name").s(), stage.get("status").s(), stage.get("findings").arr().len(),
            plain(stage.get("reason").s()), stage.get("digest").s()
        );
    }
    s += "\n## Scope\n\n```json\n";
    s += &stages[0].get("data").pretty();
    s += "\n```\n\n## Repositories\n\n| Path | Why it was read | Checkouts | Branches |\n|-|-|-|-|\n";
    for (repo, local) in stages[2].at("data.repositories").arr().iter().zip(stages[3].at("data.repositories").arr()) {
        s += &format!(
            "| {} | {} | {} | {} |\n", plain(repo.get("path").s()), repo.get("why").s(), repo.get("checkouts").arr().len(),
            local.get("branches").arr().len()
        );
    }
    s += "\n## Requirements against the code\n\nA name that is in the code is not a test: nothing here is marked as verified.\n\n";
    if let Json::Obj(counts) = stages[6].at("data.counts") {
        s.extend(counts.iter().map(|(status, n)| format!("- {status}: {}\n", n.dump())));
    }
    s += &left_out_section(stages);
    s += "\n## Findings\n\n| ID | Priority | Rule | Project | What | Evidence |\n|-|-|-|-|-|-|\n";
    for f in findings {
        let cell = |k: &str| plain(f.get(k).s());
        s += &format!(
            "| {} | P{} | {} | {} | {} | {} |\n", cell("id"), priority(f), cell("rule"), cell("project"), cell("what"), cell("evidence")
        );
    }
    s
}

type Write = dyn Fn(&Path, &str) -> Result<(), String>;

/// Everything a stage left out, with its reason: (count, why, the first names).
fn left_out(stages: &[Json]) -> Vec<(String, String, Vec<String>)> {
    let rows = stages.iter().flat_map(|s| s.at("data.left_out").arr());
    rows.map(|r| (r.get("count").dump(), r.get("why").s().to_string(), r.get("named").arr().iter().map(|n| n.s().to_string()).collect())).collect()
}

fn left_out_section(stages: &[Json]) -> String {
    let rows = left_out(stages);
    if rows.is_empty() {
        return String::new();
    }
    let mut s = String::from("\n## Left out\n\n");
    for (count, why, named) in rows {
        let first: Vec<String> = named.iter().take(3).map(|n| plain(n)).collect();
        s += &format!("- {count} left out, because {why}. For example: {}\n", first.join("; "));
    }
    s += "\nThe stage records name up to 20 of each.\n";
    s
}

/// Writes every file of the run and gives back their names and digests. `before`: the 13 stages before the report.
pub fn write_all(dir: &Path, before: &[Json], write: &Write) -> Result<Vec<(String, String)>, String> {
    let findings = before[12].at("data.findings").arr();
    let plan = findings.iter().enumerate().map(|(n, f)| {
        format!(
            "{{\"order\":{},\"finding\":{},\"priority\":{},\"project\":{},\"do\":{},\"done_by_the_audit\":false}}",
            n + 1, js(f.get("id").s()), priority(f), js(f.get("project").s()), js(step(f.get("rule").s()))
        )
    });
    let stages = before.iter().map(|s| {
        format!(
            "{{\"name\":{},\"status\":{},\"reason\":{},\"digest\":{}}}",
            js(s.get("name").s()), js(s.get("status").s()), js(s.get("reason").s()), js(s.get("digest").s())
        )
    });
    let data = |stage: usize| before[stage - 1].get("data").dump();
    let files = [
        ("manifest.json", format!("{{\"scope\":{},\"stages\":[{}]}}\n", data(1), stages.collect::<Vec<_>>().join(","))),
        ("requirements.ndjson", ndjson(before[6].at("data.requirements").arr())),
        ("findings.ndjson", ndjson(findings)),
        ("timeline.ndjson", ndjson(before[5].at("data.events").arr())),
        (
            "repository-state.json",
            format!("{{\"found\":{},\"local\":{},\"remote\":{},\"links\":{}}}\n", data(3), data(4), data(5), data(10)),
        ),
        ("verification.json", data(12) + "\n"),
        ("recovery-plan.json", format!("{{\"steps\":[{}]}}\n", plan.collect::<Vec<_>>().join(","))),
        ("audit-human.md", human(before, findings)),
        ("audit-technical.md", technical(before, findings)),
    ];
    let mut made = Vec::new();
    for (name, text) in files {
        write(&dir.join(name), &text)?;
        made.push((name.to_string(), sha256(text.as_bytes())));
    }
    let sources = fs::read(dir.join("sources.ndjson")).map_err(|e| format!("sources.ndjson: {e}"))?;
    made.push(("sources.ndjson".into(), sha256(&sources)));
    made.sort();
    let rows: Vec<String> = made.iter().map(|(name, digest)| format!("{}:{}", js(name), js(digest))).collect();
    let proof = format!("{{\"version\":{},\"model_calls\":0,\"sha256\":{{{}}}}}\n", js(env!("CARGO_PKG_VERSION")), rows.join(","));
    write(&dir.join("proof.json"), &proof)?;
    Ok(made)
}

/// The files that are missing or are not as the run wrote them.
pub fn changed(dir: &Path, last: &Json) -> Vec<String> {
    let same = |f: &&Json| fs::read(dir.join(f.get("name").s())).is_ok_and(|bytes| sha256(&bytes) == f.get("sha256").s());
    last.at("data.files").arr().iter().filter(|f| !same(f)).map(|f| f.get("name").s().to_string()).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_cause_is_one_line_and_the_rest_is_counted() {
        let row = |rule: &str, p: usize, n: usize| {
            crate::json::parse(&format!("{{\"rule\":\"{rule}\",\"priority\":{p},\"project\":\"x\",\"what\":\"w{n}\",\"evidence\":\"e{n}\"}}")).unwrap()
        };
        let mut all: Vec<Json> = (0..50).map(|n| row("missing-dependency", 1, n)).collect();
        all.push(row("conflict", 0, 99));
        let text = causes(&all);
        assert!(text.find("w99").unwrap() < text.find("50 of the same kind").unwrap(), "{text}");
        assert!(text.contains("and 47 more") && !text.contains("w3 ") && !text.contains("other kinds"), "{text}");
        let many: Vec<Json> = (0..23).map(|n| row(&format!("rule-{n}"), 2, n)).collect();
        assert!(causes(&many).contains("3 more findings of 3 other kinds"), "{}", causes(&many));
    }

    #[test]
    fn text_from_outside_stays_text() {
        assert_eq!(plain("a|b\n<img> [x](http://y) `c`"), "a\\|b &lt;img> \\[x\\](http://y) \\`c\\`");
    }
}
