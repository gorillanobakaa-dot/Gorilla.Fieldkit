use super::*;
use std::{
    fs,
    sync::atomic::{AtomicUsize, Ordering},
};
static ID: AtomicUsize = AtomicUsize::new(0);

struct Repo(PathBuf);
impl Repo {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "tidy-fixture-{}-{}",
            std::process::id(),
            ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        let r = Self(path);
        r.g(&["init", "-q", "-b", "main"]);
        r.g(&["config", "user.name", "fixture"]);
        r.g(&["config", "user.email", "fixture"]);
        r.save("file", "base\n", "base");
        r.g(&["tag", "base"]);
        r
    }
    fn g(&self, args: &[&str]) -> String {
        git(&self.0, args).unwrap().trim().into()
    }
    fn save(&self, file: &str, bytes: &str, msg: &str) {
        fs::write(self.0.join(file), bytes).unwrap();
        self.g(&["add", "--", file]);
        self.g(&["commit", "-qm", msg]);
    }
    fn proof(&self, branch: &str, release: &str) -> Proof {
        let release = self.g(&["rev-parse", release]);
        classify_with_context(
            &self.0,
            Path::new(&self.g(&["rev-parse", "--path-format=absolute", "--git-common-dir"])),
            &self.g(&["rev-parse", branch]),
            &release,
            &self.g(&["rev-parse", &format!("{release}^{{tree}}")]),
        )
        .unwrap()
    }
}
impl Drop for Repo {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn release_can_lag_main_and_preserves_conflicts() {
    let r = Repo::new();
    r.g(&["checkout", "-qb", "feature"]);
    r.save("file", "feature\n", "feature");
    r.g(&["tag", "published-before-change", "base"]);
    assert_eq!(r.proof("feature", "published-before-change").state, "READY");
    r.g(&["checkout", "-q", "main"]);
    r.save("file", "main\n", "release tests");
    let p = r.proof("feature", "main");
    assert_eq!(p.class, "NOT-IN-RELEASE");
    assert!(p.state.contains("CONFLICT file"));
    assert_eq!(r.proof("base", "main").class, "MERGED");
}

#[test]
fn empty_checkpoint_is_distinct_from_tree_reset() {
    let r = Repo::new();
    r.g(&["commit", "--allow-empty", "-qm", "checkpoint"]);
    assert_eq!(r.proof("HEAD", "base").class, "EMPTY");
    r.save("file", "missing work\n", "change");
    r.save("file", "base\n", "reset contents");
    assert_eq!(r.proof("HEAD", "base").class, "UNPROVEN");
}

#[test]
fn cherry_pick_reword_and_squash_have_content_evidence() {
    let r = Repo::new();
    r.g(&["checkout", "-qb", "feature"]);
    r.save("file", "shared\n", "original");
    r.g(&["checkout", "-q", "main"]);
    r.save("other", "release only\n", "unrelated");
    r.g(&["cherry-pick", "feature"]);
    r.g(&["commit", "--amend", "-qm", "reword on new base"]);
    assert_eq!(r.proof("feature", "main").class, "SAME-PATCH");
    r.g(&["checkout", "-q", "feature"]);
    r.save("two", "second\n", "two");
    r.g(&["checkout", "-q", "main"]);
    r.g(&["checkout", "-qb", "squash", "base"]);
    r.g(&["merge", "--squash", "feature"]);
    r.g(&["commit", "-qm", "combined"]);
    assert_eq!(r.proof("feature", "squash").class, "SAME-TREE");
}

#[test]
fn compatible_reimplementation_and_failed_port() {
    let r = Repo::new();
    let base = (0..30).map(|n| format!("line {n}\n")).collect::<String>();
    r.save("file", &base, "long base");
    r.g(&["checkout", "-qb", "feature"]);
    r.g(&["mv", "file", "renamed"]);
    r.g(&["commit", "-qm", "move"]);
    r.g(&["checkout", "-q", "main"]);
    r.g(&["mv", "file", "renamed"]);
    r.save(
        "renamed",
        &base.replace("line 4\n", "release extension\n"),
        "ported move",
    );
    let tip = r.g(&["rev-parse", "feature"]);
    let release = r.g(&["rev-parse", "main"]);
    assert_eq!(r.proof("feature", "main").class, "SUPERSEDED");
    let dir = r.0.join("state/tidy/ports");
    fs::create_dir_all(&dir).unwrap();
    let receipt = object(vec![
        ("tip", string(&tip)),
        ("release", string(&release)),
        ("build", string("passed")),
        ("release_tests", string("failed")),
        ("evidence", string("permission test failed")),
        ("files", Json::Arr(vec![string("file")])),
    ]);
    fs::write(dir.join(format!("{tip}-{release}.json")), receipt.dump()).unwrap();
    assert_eq!(r.proof("feature", "main").class, "PORT-FAILED");
}

#[test]
fn all_detached_dirty_worktrees_and_offline_reference() {
    let r = Repo::new();
    // Put checkouts next to the repository so they are never nested in its status.
    let root = r.0.with_extension("trees");
    fs::create_dir(&root).unwrap();
    for i in 1..50 {
        let wt = root.join(format!("detached {i}"));
        r.g(&[
            "worktree",
            "add",
            "-q",
            "--detach",
            wt.to_str().unwrap(),
            "HEAD",
        ]);
        fs::write(wt.join("pending"), "work").unwrap();
    }
    let (items, dirty) = inventory(&r.0).unwrap();
    assert_eq!(
        items.keys().filter(|s| s.starts_with("worktree ")).count(),
        50
    );
    assert_eq!(
        dirty
            .iter()
            .filter(|r| r.proof.class == "REAL-WORK")
            .count(),
        49
    );
    let (report, open) = run(&r.0, Some("base")).unwrap();
    assert!(open);
    assert!(report
        .get("rows")
        .arr()
        .iter()
        .any(|r| r.get("class").s() == "UNPROVEN"));
    assert!(root.join("detached 49/pending").exists());
    fs::remove_dir_all(root).unwrap();
}
