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
    if let Some(port) = crate::port::failed(dir, tip, release)? {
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
    let cherry = git(dir, &["cherry", "-v", release, tip, &base])?;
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
    let release_tree = rev(dir, &format!("{release}^{{tree}}"))?;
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
        let mut superseding = Vec::new();
        for path in &files {
            let entry = |commit| {
                git(
                    dir,
                    &["--literal-pathspecs", "ls-tree", "-z", commit, "--", path],
                )
            };
            identical &= entry(tip)? == entry(release)?;
            superseding.push(git(
                dir,
                &[
                    "--literal-pathspecs",
                    "log",
                    "--format=%H",
                    &format!("{base}..{release}"),
                    "--",
                    path,
                ],
            )?);
        }
        if identical {
            (
                "SAME-CONTENT",
                format!("all touched release entries match tip; tree {tree}"),
            )
        } else if superseding.iter().all(|s| !s.trim().is_empty()) {
            (
                "SUPERSEDED",
                format!(
                    "git merge-tree {release} {tip} = {release_tree}; release commits {}",
                    superseding.join(" ")
                ),
            )
        } else {
            ("UNPROVEN", format!("unexplained merge result {tree}"))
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
