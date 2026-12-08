use crate::git::{git, invoke, oid, rev, Result};
use std::path::Path;

#[derive(Debug)]
pub struct Proof {
    pub class: &'static str,
    pub evidence: String,
    pub files: Vec<String>,
    pub state: String,
}

impl Proof {
    pub fn new(class: &'static str, evidence: String) -> Self {
        Self {
            class,
            evidence,
            files: Vec::new(),
            state: String::new(),
        }
    }
}

pub fn classify(dir: &Path, tip: &str, release: &str) -> Result<Proof> {
    let common = git(dir, &["rev-parse", "--path-format=absolute", "--git-common-dir"])?;
    let release_tree = rev(dir, &format!("{release}^{{tree}}"))?;
    classify_with_context(dir, Path::new(common.trim()), tip, release, &release_tree)
}

pub fn classify_with_context(
    dir: &Path,
    common_dir: &Path,
    tip: &str,
    release: &str,
    release_tree: &str,
) -> Result<Proof> {
    if let Some(port) = crate::port::failed_in(dir, common_dir, tip, release)? {
        return Ok(port);
    }
    let base = oid(&git(dir, &["merge-base", tip, release])?)?;
    let evidence = format!("base={base} tip={tip} release={release}");
    if base == tip {
        return Ok(Proof::new(
            "MERGED",
            format!("git merge-base {tip} {release} = {base}"),
        ));
    }
    let paths = git(
        dir,
        &["diff", "--no-renames", "--name-only", "-z", &base, tip],
    )?;
    let files: Vec<_> = paths.split_terminator('\0').map(str::to_string).collect();
    if files.is_empty() {
        let history = git(
            dir,
            &[
                "log",
                "--format=",
                "--name-only",
                "-m",
                &format!("{base}..{tip}"),
            ],
        )?;
        return Ok(if history.trim().is_empty() {
            Proof::new(
                "EMPTY",
                format!("{evidence}; every checkpoint has an empty diff"),
            )
        } else {
            Proof::new(
                "UNPROVEN",
                format!("{evidence}; empty net diff after nonempty changes"),
            )
        });
    }
    let range = format!("{base}..{tip}");
    let merges = git(dir, &["rev-list", "--merges", &range])?;
    let cherry = if merges.trim().is_empty() {
        git(dir, &["cherry", "-v", release, tip, &base])?
    } else {
        String::new()
    };
    let merged = invoke(
        dir,
        "git",
        &[
            "merge-tree",
            "--write-tree",
            "--name-only",
            "-z",
            release,
            tip,
        ],
    )?;
    let clean = match merged.status.code() {
        Some(0) => true,
        Some(1) => false,
        code => return Err(format!("git merge-tree failed: {code:?}")),
    };
    let output =
        String::from_utf8(merged.stdout).map_err(|_| "unrepresentable merge-tree output")?;
    let mut fields = output.split('\0');
    let tree = oid(fields.next().unwrap_or(""))?;
    let same = clean && tree == release_tree;
    let (class, reason) = if merges.trim().is_empty()
        && !cherry.is_empty()
        && cherry.lines().all(|l| l.starts_with("- "))
    {
        (
            "SAME-PATCH",
            format!("git cherry -v {release} {tip} {base}: {cherry}"),
        )
    } else if same && crate::reverse::applies(dir, &base, tip, release)? {
        ("SAME-TREE", format!("git apply --cached --reverse --check of {base}..{tip} against {release}; merge tree {tree}"))
    } else if same {
        let mut identical = true;
        for chunk in files.chunks(100) {
            let mut tip_args = vec!["--literal-pathspecs", "ls-tree", "-z", tip, "--"];
            tip_args.extend(chunk.iter().map(String::as_str));
            let mut rel_args = vec!["--literal-pathspecs", "ls-tree", "-z", release, "--"];
            rel_args.extend(chunk.iter().map(String::as_str));
            if git(dir, &tip_args)? != git(dir, &rel_args)? {
                identical = false;
                break;
            }
        }
        if identical {
            (
                "SAME-CONTENT",
                format!("all touched release entries match tip; tree {tree}"),
            )
        } else {
            let mut touched: std::collections::BTreeSet<String> = std::collections::BTreeSet::new();
            let mut commits: Vec<String> = Vec::new();
            let rel_range = format!("{base}..{release}");
            for chunk in files.chunks(100) {
                let mut log_args = vec![
                    "--literal-pathspecs",
                    "log",
                    "--format=%x00%H%x00",
                    "--name-only",
                    "--no-renames",
                    "-m",
                    "-z",
                    &rel_range,
                    "--",
                ];
                log_args.extend(chunk.iter().map(String::as_str));
                let raw = git(dir, &log_args)?;
                let mut current_commit = String::new();
                for token in raw.split('\0') {
                    let t = token.trim_matches('\n');
                    if t.is_empty() {
                        continue;
                    }
                    if t.len() == 40 && t.bytes().all(|b| b.is_ascii_hexdigit()) {
                        current_commit = t.to_owned();
                    } else if !current_commit.is_empty() {
                        touched.insert(t.to_owned());
                        if !commits.contains(&current_commit) {
                            commits.push(current_commit.clone());
                        }
                    }
                }
            }
            if files.iter().all(|f| touched.contains(f)) {
                (
                    "SUPERSEDED",
                    format!(
                        "git merge-tree {release} {tip} = {release_tree}; release commits {}",
                        commits.join(" ")
                    ),
                )
            } else {
                ("UNPROVEN", format!("unexplained merge result {tree}"))
            }
        }
    } else {
        (
            "NOT-IN-RELEASE",
            git(dir, &["diff", "--numstat", &base, tip])?,
        )
    };
    let conflicts: Vec<_> = fields.take_while(|s| !s.is_empty()).collect();
    Ok(Proof {
        class,
        evidence: format!("{evidence}; {reason}"),
        files,
        state: if class == "SAME-PATCH" && !same {
            format!("HISTORICAL-PATCH: release tree differs; retain {tip}")
        } else if clean {
            "READY".into()
        } else {
            format!("CONFLICT {}", conflicts.join(", "))
        },
    })
}
