use crate::{
    git::{git, rev, Result},
    json::Json,
    object, string,
};
use std::path::Path;

pub fn check(dir: &Path, lines: &str, report: &Json) -> Vec<Json> {
    lines
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .map(|claim| {
            let answer = verify(dir, claim, report);
            let (state, evidence) = match answer {
                Ok((true, why)) => ("CONFIRMED", why),
                Ok((false, why)) => ("REFUTED", why),
                Err(why) => ("NOT VERIFIED", why),
            };
            object(vec![
                ("claim", string(claim)),
                ("verdict", string(state)),
                ("evidence", string(&evidence)),
            ])
        })
        .collect()
}

fn verify(dir: &Path, line: &str, report: &Json) -> Result<(bool, String)> {
    let release = report.get("release").s();
    if release.is_empty() {
        return Err("published tag unresolved".into());
    }
    let words: Vec<_> = line.split_whitespace().collect();
    match words.as_slice() {
        ["tag", "==", "main"] | ["tag", _, "==", "main"] => {
            let main = rev(dir, "refs/remotes/origin/main")?;
            Ok((
                main == release && (words.len() == 3 || words[1] == report.get("tag").s()),
                format!(
                    "git rev-parse origin/main = {main}; published {} = {release}",
                    report.get("tag").s()
                ),
            ))
        }
        [n, "behind"] | ["local", "main", n, "behind"] => {
            let expected: usize = n.parse().map_err(|_| "expected a commit count")?;
            let count = git(
                dir,
                &[
                    "rev-list",
                    "--count",
                    "refs/heads/main..refs/remotes/origin/main",
                ],
            )?;
            Ok((
                count.trim().parse::<usize>().ok() == Some(expected),
                format!("git rev-list --count main..origin/main = {}", count.trim()),
            ))
        }
        ["branch", name, "unmerged"] => {
            let r = report
                .get("rows")
                .arr()
                .iter()
                .find(|r| r.get("item").s() == format!("refs/heads/{name}"))
                .ok_or("branch missing from inventory")?;
            if r.get("class").s() == "UNPROVEN" {
                return Err(r.get("proof").s().into());
            }
            Ok((
                matches!(r.get("class").s(), "NOT-IN-RELEASE" | "PORT-FAILED"),
                r.get("proof").s().into(),
            ))
        }
        _ => Err("supported claims: tag [TAG] == main, N behind, branch NAME unmerged".into()),
    }
}
