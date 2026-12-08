mod claims;
#[cfg(test)]
mod fixtures;
mod git;
#[allow(dead_code)]
#[path = "../../gorilla-audit/src/json.rs"]
mod json;
mod port;
mod proof;
mod reverse;

use git::{git, oid, read, rev, Result};
use json::Json;
use proof::{classify, classify_with_context, Proof};
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    path::{Path, PathBuf},
    thread,
};

fn string(value: &str) -> Json {
    Json::Str(value.to_owned())
}
fn object(entries: Vec<(&str, Json)>) -> Json {
    Json::Obj(
        entries
            .into_iter()
            .map(|(k, v)| (k.to_owned(), v))
            .collect(),
    )
}

struct Row {
    item: String,
    tip: String,
    proof: Proof,
}

impl Row {
    fn json(&self) -> Json {
        object(vec![
            ("item", string(&self.item)),
            ("tip", string(&self.tip)),
            ("class", string(self.proof.class)),
            ("proof", string(&self.proof.evidence)),
            (
                "files",
                Json::Arr(self.proof.files.iter().map(|f| string(f)).collect()),
            ),
            ("state", string(&self.proof.state)),
            (
                "next",
                string(if self.open() {
                    "fieldkit tidy plan"
                } else {
                    "fieldkit tidy verify"
                }),
            ),
        ])
    }
    fn open(&self) -> bool {
        matches!(
            self.proof.class,
            "NOT-IN-RELEASE" | "UNPROVEN" | "PORT-FAILED" | "REAL-WORK"
        )
    }
}

fn inventory(dir: &Path) -> Result<(BTreeMap<String, String>, Vec<Row>)> {
    let mut items = BTreeMap::new();
    for line in git(
        dir,
        &[
            "for-each-ref",
            "--format=%(refname) %(objectname) %(symref)",
            "refs/heads",
            "refs/remotes/origin",
        ],
    )?
    .lines()
    {
        let parts: Vec<_> = line.split(' ').collect();
        if parts.len() != 3 {
            return Err("unexpected ref record".into());
        }
        if parts[2].is_empty() {
            items.insert(parts[0].into(), oid(parts[1])?);
        }
    }
    let mut dirty = Vec::new();
    for record in git(dir, &["worktree", "list", "--porcelain", "-z"])?
        .split("\0\0")
        .filter(|s| !s.is_empty())
    {
        let fields: Vec<_> = record.split('\0').collect();
        let path = fields
            .first()
            .and_then(|s| s.strip_prefix("worktree "))
            .ok_or("missing worktree path")?;
        if fields.contains(&"bare") {
            continue;
        }
        let head = fields
            .iter()
            .find_map(|s| s.strip_prefix("HEAD "))
            .ok_or("missing worktree head")?;
        items.insert(format!("worktree {path}"), oid(head)?);
        let status = if Path::new(path).is_dir() {
            git(
                Path::new(path),
                &[
                    "status",
                    "--porcelain=v1",
                    "-z",
                    "-uall",
                    "--no-renames",
                    "--ignore-submodules=none",
                ],
            )
        } else {
            Err("worktree inaccessible".into())
        };
        match status {
            Ok(s) => {
                for file in s.split_terminator('\0') {
                    let name = file.get(3..).ok_or("invalid status record")?;
                    let tracked = !file.starts_with("??");
                    let noise = tracked
                        && include_str!("../state-noise.txt")
                            .lines()
                            .any(|s| !s.is_empty() && s == name);
                    let mut proof = Proof::new(
                        if noise { "STATE-NOISE" } else { "REAL-WORK" },
                        format!("DIRTY-STATE git status: {file}"),
                    );
                    proof.files.push(name.into());
                    dirty.push(Row {
                        item: format!("worktree {path}"),
                        tip: head.into(),
                        proof,
                    });
                }
            }
            Err(error) => dirty.push(Row {
                item: format!("worktree {path}"),
                tip: head.into(),
                proof: Proof::new("UNPROVEN", error),
            }),
        }
    }
    Ok((items, dirty))
}

fn release(dir: &Path, reference: Option<&str>) -> Result<(String, String)> {
    // Always ask the remote, even for a requested tag. A stale local tag cannot authorize cleanup.
    let tag = match reference {
        Some(tag) => tag.to_owned(),
        None => read(
            dir,
            "gh",
            &["release", "view", "--json", "tagName", "--jq", ".tagName"],
        )?
        .trim()
        .to_owned(),
    };
    git(dir, &["check-ref-format", &format!("refs/tags/{tag}")])?;
    let tag_ref = format!("refs/tags/{tag}");
    let slug = read(
        dir,
        "gh",
        &[
            "repo",
            "view",
            "--json",
            "nameWithOwner",
            "--jq",
            ".nameWithOwner",
        ],
    )?;
    let slug = slug.trim();
    let sha = oid(&read(
        dir,
        "gh",
        &[
            "api",
            &format!("repos/{slug}/commits/{tag_ref}"),
            "--jq",
            ".sha",
        ],
    )?)?;
    if rev(dir, &format!("{tag_ref}^{{commit}}"))? != sha {
        return Err(format!("local {tag_ref} differs from published {sha}"));
    }
    Ok((tag, sha))
}

fn run(dir: &Path, reference: Option<&str>) -> Result<(Json, bool)> {
    let (items, mut rows) = inventory(dir)?;
    let reference = release(dir, reference);
    let (tag, sha) = reference.clone().unwrap_or_default();
    let tips: Vec<_> = items
        .values()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let workers = thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(1)
        .min(4);
    let common = git(dir, &["rev-parse", "--path-format=absolute", "--git-common-dir"])?;
    let common_dir = PathBuf::from(common.trim());
    let release_tree = reference
        .as_ref()
        .map_err(Clone::clone)
        .and_then(|(_, release)| rev(dir, &format!("{release}^{{tree}}")));
    let mut results = BTreeMap::new();
    thread::scope(|scope| -> Result<()> {
        let mut jobs = Vec::new();
        let size = tips.len().div_ceil(workers).max(1);
        for chunk in tips.chunks(size) {
            let published = &reference;
            let common_ref = &common_dir;
            let tree_ref = &release_tree;
            jobs.push(scope.spawn(move || {
                chunk
                    .iter()
                    .map(|tip| {
                        let proof = published
                            .as_ref()
                            .map_err(Clone::clone)
                            .and_then(|(_, release)| {
                                let tree = tree_ref.as_ref().map_err(Clone::clone)?;
                                classify_with_context(dir, common_ref, tip, release, tree)
                            })
                            .unwrap_or_else(|e| Proof::new("UNPROVEN", e));
                        ((**tip).clone(), proof)
                    })
                    .collect::<Vec<_>>()
            }));
        }
        for job in jobs {
            results.extend(job.join().map_err(|_| "classification worker stopped")?);
        }
        Ok(())
    })?;
    for (item, tip) in items {
        let p = results.get(&tip).ok_or("missing classification")?;
        rows.push(Row {
            item,
            tip,
            proof: Proof {
                class: p.class,
                evidence: p.evidence.clone(),
                files: p.files.clone(),
                state: p.state.clone(),
            },
        });
    }
    let open = reference.is_err() || rows.iter().any(Row::open);
    Ok((
        object(vec![
            ("tag", string(&tag)),
            ("release", string(&sha)),
            ("rows", Json::Arr(rows.iter().map(Row::json).collect())),
        ]),
        open,
    ))
}

fn main() {
    let mut args = env::args().skip(1);
    let mut dir = PathBuf::from(".");
    let mut reference = None;
    let mut json = false;
    let mut claims_path = None;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "prove" => (),
            "--repo" => dir = args.next().map(PathBuf::from).unwrap_or_default(),
            "--claims" => claims_path = args.next(),
            "--ref" => reference = args.next(),
            "--json" => json = true,
            _ => {
                eprintln!("Usage: fieldkit tidy prove [--repo PATH] [--ref TAG] [--json]");
                std::process::exit(2);
            }
        }
    }
    let (mut report, mut open) = run(&dir, reference.as_deref()).unwrap_or_else(|e| {
        let row = Row {
            item: "repository".into(),
            tip: String::new(),
            proof: Proof::new("UNPROVEN", e),
        };
        (object(vec![("rows", Json::Arr(vec![row.json()]))]), true)
    });
    if let Some(path) = claims_path {
        let claims = std::fs::read_to_string(&path)
            .map(|s| claims::check(&dir, &s, &report))
            .unwrap_or_else(|e| {
                vec![object(vec![
                    ("claim", string(&path)),
                    ("verdict", string("NOT VERIFIED")),
                    ("evidence", string(&e.to_string())),
                ])]
            });
        open |= claims.iter().any(|c| c.get("verdict").s() != "CONFIRMED");
        if !json {
            for c in &claims {
                println!(
                    "{} {} {}",
                    c.get("verdict").s(),
                    c.get("claim").s(),
                    c.get("evidence").s()
                );
            }
        }
        if let Json::Obj(fields) = &mut report {
            fields.push(("claims".into(), Json::Arr(claims)));
        }
    }
    if json {
        println!("{}", report.dump());
    } else {
        println!(
            "Release {} {}",
            report.get("tag").s(),
            report.get("release").s()
        );
        for row in report.get("rows").arr() {
            println!(
                "{}\t{}\t{}\t{}\tNEXT: {}",
                row.get("item").s(),
                row.get("class").s(),
                row.get("proof").s(),
                row.get("state").s(),
                row.get("next").s()
            );
        }
        println!("NEXT: fieldkit tidy plan");
    }
    std::process::exit(if open { 3 } else { 0 });
}
