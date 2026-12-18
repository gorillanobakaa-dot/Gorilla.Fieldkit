//! What is not somebody's unfinished work (found by the pilot of 2026-12-07). Whatever is left out is counted and
//! named in the report with its reason: nothing disappears unseen. Folder names are matched whole.

use std::collections::BTreeMap;

use crate::js;

fn parts(path: &str) -> Vec<String> {
    path.replace('\\', "/").split('/').filter(|p| !p.is_empty()).map(str::to_lowercase).collect()
}

const THIRD: &[&str] = &["vendor", "third_party", "third-party", "thirdparty", "node_modules", "site-packages"];

/// Why a document is not a plan. `path` is seen from the folder that is audited.
pub fn not_a_plan(path: &str) -> Option<&'static str> {
    let parts = parts(path);
    let (name, folders) = parts.split_last()?;
    if folders.iter().any(|f| THIRD.contains(&f.as_str())) {
        return Some("it is a document of third-party code");
    }
    if folders.iter().any(|f| f == "rule_docs") {
        return Some("it is the text of review rules");
    }
    // A dated folder or a copied memory under state/ is a copy; state/coordination/PLAN.md is not.
    let dated = |f: &String| f.len() >= 8 && f.bytes().take(8).all(|b| b.is_ascii_digit());
    if let Some(at) = folders.iter().position(|f| f == "state") {
        if folders[at + 1..].iter().any(dated) || name.ends_with("-memory.md") {
            return Some("it is a copy of notes under state/");
        }
    }
    let stem = name.split('.').next().unwrap_or("");
    let log = ["changes", "history"].contains(&stem) || name.starts_with("changelog") || name.contains("release-notes");
    (log || folders.iter().any(|f| f == "changelogs")).then_some("it is a changelog or release notes")
}

/// Why a repository that was only found (not named with --repo) is not a project.
pub fn not_a_project(path: &str) -> Option<&'static str> {
    let parts = parts(path);
    if parts.iter().any(|p| THIRD.contains(&p.as_str())) {
        return Some("it is third-party code");
    }
    // `Vault.Do.Not.Delete`, `backups/`, `x-backup-20261101`: a kept copy. `backup-tool` is a project.
    let dated = |p: &String| p.split(['-', '_', '.']).any(|w| w.len() == 8 && w.bytes().all(|b| b.is_ascii_digit()));
    if parts.iter().any(|p| ["backup", "backups", "vault"].contains(&p.as_str()) || p.starts_with("vault.") || (p.contains("backup") && dated(p))) {
        return Some("it is a backup");
    }
    if parts.iter().any(|p| p == "build.work") {
        return Some("it is a build copy");
    }
    if parts.iter().any(|p| ["dist", "build", "target", "out"].contains(&p.as_str())) {
        return Some("it is a build copy");
    }
    if parts.iter().any(|p| ["e2e", "testdata", "fixtures"].contains(&p.as_str())) {
        return Some("it is test data");
    }
    // `model-tests/run10/ws/repo`: a folder of tests or checks, and under it the folder of one run.
    let of_tests = |p: &String| p.split(['-', '_', '.']).any(|w| ["test", "tests", "checks"].contains(&w));
    let of_a_run = |p: &String| p == "ws" || p == "workspace" || p.strip_prefix("run").is_some_and(|r| r.is_empty() || r.starts_with(|c: char| c.is_ascii_digit()));
    let at = parts.iter().position(of_tests)?;
    parts[at + 1..].iter().any(of_a_run).then_some("it is a test workspace")
}

/// A changed file that a tool writes by itself, or test data: shown together and lower, never dropped.
pub fn is_log(path: &str) -> bool {
    let parts = parts(path);
    let Some((name, folders)) = parts.split_last() else { return false };
    let under = |names: &[&str]| folders.iter().any(|f| names.contains(&f.as_str()));
    name.ends_with(".log")
        || (under(&["state", "logs"]) && (name.ends_with(".jsonl") || name.ends_with(".lock")))
        || under(&["testdata", "fixtures"])
}

/// A reference in a plan as a name of code. None: a commit ID or a wildcard, which no file can contain as written.
pub fn code_ref(text: &str) -> Option<String> {
    let hex = (7..=40).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_hexdigit()) && text.bytes().any(|b| b.is_ascii_digit());
    if hex || text.contains('*') {
        return None;
    }
    // `file.go:185` names the file.
    let name = match text.rsplit_once(':') {
        Some((name, line)) if !name.is_empty() && !line.is_empty() && line.bytes().all(|b| b.is_ascii_digit()) => name,
        _ => text,
    };
    Some(name.to_string())
}

/// Whether a plan line asks for something. A line that only describes is not missing code.
pub fn asks(line: &str) -> bool {
    const MODAL: &[&str] = &[" must ", " should ", " shall ", " needs to ", " need to ", " has to ", " trebuie "];
    const VERBS: &[&str] = &[
        "add", "create", "write", "wrote", "implement", "build", "make", "fix", "remove", "delete", "replace", "support",
        "update", "wire", "register", "expose", "move", "rename", "check", "refuse", "show", "return", "read", "save",
        "record", "test", "install", "ship", "use", "run", "keep", "stop", "print", "detect", "adaugă", "adauga",
        "implementează", "implementeaza", "creează", "creeaza", "repară", "repara", "scrie", "șterge", "sterge", "mută", "muta",
    ];
    let low = line.to_lowercase().replace(['*', '`', '_'], "");
    let body = low.trim().trim_start_matches(|c: char| c == '-' || c == '+' || c == '.' || c == ')' || c.is_ascii_digit()).trim_start();
    if body.starts_with("[ ]") || body.starts_with("[x]") || MODAL.iter().any(|m| format!(" {body} ").contains(m)) {
        return true;
    }
    let starts = |text: &str| text.split(|c: char| !c.is_alphabetic()).next().is_some_and(|w| VERBS.contains(&w));
    starts(body) || body.split_once(": ").is_some_and(|(_, after)| starts(after.trim_start()))
}

/// What a stage left out: reason -> what.
#[derive(Default)]
pub struct LeftOut(BTreeMap<String, Vec<String>>);

impl LeftOut {
    pub fn add(&mut self, why: &str, what: &str) {
        self.0.entry(why.to_string()).or_default().push(what.to_string());
    }

    /// A list for the stage's data; at most 20 are named, all are counted.
    pub fn json(&self) -> String {
        let rows: Vec<String> = self.0.iter().map(|(why, what)| {
            let named: Vec<String> = what.iter().take(20).map(|w| js(w)).collect();
            format!("{{\"why\":{},\"count\":{},\"named\":[{}]}}", js(why), what.len(), named.join(","))
        }).collect();
        format!("[{}]", rows.join(","))
    }
}

/// The file in the audited folder that accepts findings by ID, one per line: `ID-or-its-start  why`.
pub const ACCEPT: &str = ".gorilla-audit-accept";

/// The lines of an accept file: (ID or its first 8+ characters, why). A line without a reason accepts nothing:
/// a finding is never silenced without a written why. `#` starts a comment.
pub fn accepted(text: &str) -> Vec<(String, String)> {
    text.lines()
        .map(|l| l.split('#').next().unwrap_or("").trim())
        .filter_map(|l| l.split_once(char::is_whitespace))
        .map(|(id, why)| (id.to_string(), why.trim().to_string()))
        .filter(|(id, why)| id.len() >= 8 && !why.is_empty())
        .collect()
}

/// Why this finding is accepted, if a line of the accept file names it.
pub fn accepted_why<'a>(list: &'a [(String, String)], id: &str) -> Option<&'a str> {
    list.iter().find(|(start, _)| !id.is_empty() && id.starts_with(start.as_str())).map(|(_, why)| why.as_str())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_accept_line_needs_a_reason_and_eight_characters() {
        let list = accepted("# comment\nabcdef1234 public client secret, documented\nabcdef99\nshort why\n\n");
        assert_eq!(list, vec![("abcdef1234".to_string(), "public client secret, documented".to_string())]);
        assert_eq!(accepted_why(&list, "abcdef1234ffff"), Some("public client secret, documented"));
        assert_eq!(accepted_why(&list, "abcdef99aaaa"), None);
        assert_eq!(accepted_why(&list, ""), None);
    }

    #[test]
    fn third_party_and_changelogs_are_not_plans_but_our_plan_is() {
        for path in ["tools/x/vendor/libc/README.md", "a/CHANGELOG.md", "CHANGELOG_2026-07-22.md", "x/v1.2-release-notes.developer.md", "Changelogs/july.md", "toolkit/rule_docs/rust.md", "HISTORY.txt", "state/adopt/20261101-150902/PLAN.md", "x/state/adopt/n/memory--MEMORY.md"] {
            assert!(not_a_plan(path).is_some(), "{path}");
        }
        for path in ["plans/release-plan.md", "docs/vendor.md", "docs/changes-to-make.md", "plans/release plan.md", "docs/release-checklist.md", "SECURITY.md", "state/coordination/PLAN.md", "state/audit/verdict.md", "plans/20261101-release.md"] {
            assert!(not_a_plan(path).is_none(), "{path}");
        }
    }

    #[test]
    fn build_copies_and_test_data_are_not_projects_but_a_project_is() {
        for path in ["dist/git-1/source-1", "x.Builds/e2e/run2/sample", "a/target/y", "tests/fixtures/repo", "B/model-tests/run10-release-137/ws/repo", "B/v0.1.154-checks/final/run/harness/ws/repo"] {
            assert!(not_a_project(path).is_some(), "{path}");
        }
        for path in ["Documents/Gorilla.firefox", "Documents/distribution", "Documents/builder", "work/samples-library", "Documents/model-tests", "Documents/test-runner/src", "Documents/health-checks", "work/runtime/ws"] {
            assert!(not_a_project(path).is_none(), "{path}");
        }
    }

    #[test]
    fn backups_vaults_and_vendor_folders_are_left_out_and_say_why() {
        for (path, why) in [("Documents/Vault.Do.Not.Delete/repo", "it is a backup"), ("x/backups/app", "it is a backup"), ("x/fieldkit-backup-20261101", "it is a backup"), ("x/Build.Work/firefox", "it is a build copy"), ("app/vendor/lib", "it is third-party code")] {
            assert_eq!(not_a_project(path), Some(why), "{path}");
        }
        // A real project is still audited.
        for path in ["Documents/backup-tool", "Documents/vaultwarden-helper", "Documents/vendor-report"] {
            assert!(not_a_project(path).is_none(), "{path}");
        }
    }

    #[test]
    fn logs_are_told_apart_from_work() {
        for path in ["state/ship-commit/attempts.jsonl", "state/releasegate/slot-0.lock", "run.log", "x/testdata/a.json"] {
            assert!(is_log(path), "{path}");
        }
        for path in ["config/versions.lock.json", "state/artifacts.json", "Cargo.lock", "src/log.rs", "data/events.jsonl"] {
            assert!(!is_log(path), "{path}");
        }
    }

    #[test]
    fn commit_ids_wildcards_and_descriptions_are_not_missing_code() {
        assert_eq!((code_ref("af1de5e"), code_ref("HW_*")), (None, None));
        assert_eq!(code_ref("coder.go:185").as_deref(), Some("coder.go"));
        for name in ["refs_present", "cafebab", "deadbeef_name", "std::fs"] {
            assert_eq!(code_ref(name).as_deref(), Some(name), "{name}");
        }
        for line in ["- [ ] add `x` to the router", "**In `coder.go:185`**: Add a Windows branch", "- the tool must read `x.toml`", "2. Implement `foo`"] {
            assert!(asks(line), "{line}");
        }
        for line in ["- We audited our code (`internal/`) in", "- Runtime introspection in a hot path: `exist`", "- **Status** Proposed implementation"] {
            assert!(!asks(line), "{line}");
        }
    }
}
