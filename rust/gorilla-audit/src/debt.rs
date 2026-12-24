//! The debt book of `relapse`: a failure seen a second time is owed a repair, and stays owed until time proves the
//! repair. `relapse debts DIR` reads the findings of a scan and opens, reopens and closes; `relapse pay ID` records a
//! repair. Saying "fixed" is not a payment: git must show that the commit is on main and that it touched the test.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use crate::json::{self, Json};
use crate::proc::command;
use crate::relapse::secs;

const HEAD: &str = "id\tstate\topened\tepisodes\tlast_seen\treopened\tpaid\tproof";
/// A paid debt closes only after logs of this many days after the repair show no new case.
pub const QUIET_DAYS: i64 = 3;

#[derive(Clone, Debug, PartialEq)]
pub struct Debt { pub id: String, pub state: String, opened: String, pub episodes: u64, last: String, pub reopened: u64, paid: String, proof: String }

pub type Book = BTreeMap<String, Debt>;

pub fn load(p: &Path) -> Result<Book, String> {
    if !p.exists() { return Ok(Book::new()); }
    let t = fs::read_to_string(p).map_err(|e| format!("{}: {e}", p.display()))?;
    let mut b = Book::new();
    for (n, l) in t.lines().enumerate().skip(1).filter(|x| !x.1.trim().is_empty()) {
        let c: Vec<&str> = l.split('\t').collect();
        // A book that cannot be read is an error: starting a new one would forgive every debt.
        let [id, state, opened, ep, last, re, paid, proof] = c[..] else { return Err(format!("{} line {}: not 8 fields", p.display(), n + 1)) };
        let num = |x: &str| x.parse::<u64>().map_err(|_| format!("{} line {}: {x} is not a number", p.display(), n + 1));
        b.insert(id.into(), Debt { id: id.into(), state: state.into(), opened: opened.into(), episodes: num(ep)?, last: last.into(), reopened: num(re)?, paid: paid.into(), proof: proof.into() });
    }
    Ok(b)
}

pub fn save(p: &Path, b: &Book) -> Result<(), String> {
    let mut t = format!("{HEAD}\n");
    for d in b.values() {
        t += &format!("{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\n", d.id, d.state, d.opened, d.episodes, d.last, d.reopened, d.paid, d.proof);
    }
    // Written beside and renamed: a stop in the middle never leaves half a book.
    let tmp = p.with_extension("tmp");
    fs::write(&tmp, t).and_then(|_| fs::rename(&tmp, p)).map_err(|e| format!("{}: {e}", p.display()))
}

/// One failure of a scan: its id, how often it came, the last time. The owner's own words are no debt of a rule.
fn cases(j: &Json) -> Vec<(String, u64, String)> {
    let num = |x: &Json, k: &str| x.get(k).num().unwrap_or(0.0) as u64;
    let mut v: Vec<_> = j.get("failures").arr().iter().filter(|f| f.get("area").s() != "owner")
        .map(|f| (f.get("rule").s().to_string(), num(f, "episodes"), f.get("last").s().to_string())).collect();
    for r in j.at("jobs.started_again").arr() {
        v.push((format!("job:{}", r.get("brief").s()), num(r, "said_nothing_left"), r.get("last").s().to_string()));
    }
    v
}

/// Brings the book up to date with a scan. Returns one line for each change.
pub fn update(b: &mut Book, j: &Json) -> Vec<String> {
    let (mut said, from, to) = (Vec::new(), j.at("period.from").text(), j.at("period.to").text());
    for (id, episodes, last) in cases(j) {
        if episodes < 2 { continue; }
        match b.get_mut(&id) {
            None => {
                said.push(format!("OPEN {id}: seen in {episodes} separate episodes"));
                b.insert(id.clone(), Debt { id, state: "open".into(), opened: to.clone(), episodes, last, reopened: 0, paid: "-".into(), proof: "-".into() });
            }
            Some(d) => {
                if d.state != "open" && secs(&last) > secs(&d.paid) {
                    said.push(format!("REOPENED {id}: came back {last}, after the repair of {}", d.paid));
                    (d.state, d.reopened) = ("open".into(), d.reopened + 1);
                }
                // A scan of other logs never makes a debt younger or smaller.
                d.episodes = d.episodes.max(episodes);
                if secs(&last) > secs(&d.last) { d.last = last; }
            }
        }
    }
    for d in b.values_mut().filter(|d| d.state == "paid") {
        // The quiet days count only when this scan looked at them: a scan that began after the repair did not.
        let looked = secs(&from) > 0 && secs(&from) <= secs(&d.paid);
        if looked && secs(&to) - secs(&d.paid) >= QUIET_DAYS * 86400 {
            d.state = "closed".into();
            said.push(format!("CLOSED {}: {QUIET_DAYS} days of logs after the repair show no new case", d.id));
        }
    }
    said
}

/// The debts still owed, the one that came back most often first.
pub fn owed(b: &Book) -> Vec<&Debt> {
    let mut v: Vec<&Debt> = b.values().filter(|d| d.state == "open").collect();
    v.sort_by(|a, b| b.reopened.cmp(&a.reopened).then(b.episodes.cmp(&a.episodes)).then(a.id.cmp(&b.id)));
    v
}

fn git(repo: &Path, a: &[&str]) -> Result<String, String> {
    let o = command("git").arg("-C").arg(repo).args(a).output().map_err(|e| format!("git did not start: {e}"))?;
    if o.status.success() { Ok(String::from_utf8_lossy(&o.stdout).trim().into()) } else { Err(String::from_utf8_lossy(&o.stderr).trim().into()) }
}

/// Is this a repair? The commit is on main and changed this test. Returns the time it was committed.
fn proven(repo: &Path, main: &str, commit: &str, test: &str) -> Result<String, String> {
    if commit.starts_with('-') || main.starts_with('-') { return Err("a commit name cannot start with -".into()); }
    let full = git(repo, &["rev-parse", "--verify", "--quiet", &format!("{commit}^{{commit}}")]).map_err(|_| format!("{commit} is no commit here"))?;
    git(repo, &["merge-base", "--is-ancestor", &full, main]).map_err(|_| format!("{commit} is not in {main}: written is not merged"))?;
    let files = git(repo, &["show", "--first-parent", "-m", "--name-only", "--format=", &full])?;
    if !files.lines().any(|f| f == test) { return Err(format!("{commit} does not change {test}: name the test that fails without the repair")); }
    git(repo, &["cat-file", "-e", &format!("{main}:{test}")]).map_err(|_| format!("{test} is no longer in {main}"))?;
    git(repo, &["show", "-s", "--format=%cI", &full])
}

pub fn pay(b: &mut Book, id: &str, repo: &Path, main: &str, commit: &str, test: &str) -> Result<String, String> {
    let d = b.get_mut(id).ok_or_else(|| format!("{id} is not in the book"))?;
    if d.state != "open" { return Err(format!("{id} is already {}", d.state)); }
    let when = proven(repo, main, commit, test)?;
    let at = crate::relapse::utc(&when).ok_or_else(|| format!("{when}: not a time"))?;
    if secs(&d.last) > secs(&at) { return Err(format!("{id} was last seen {}, after that commit ({at}): it did not stop it", d.last)); }
    (d.state, d.paid, d.proof) = ("paid".into(), at, format!("{commit} {test}"));
    Ok(format!("PAID {id}: it closes when {QUIET_DAYS} days of logs after the repair show no new case"))
}

pub fn read_scan(dir: &Path) -> Result<Json, String> {
    let p = dir.join("relapse.json");
    let t = fs::read_to_string(&p).map_err(|e| format!("{}: {e}. Run relapse scan first.", p.display()))?;
    json::parse(&t)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scan(episodes: u64, last: &str, to: &str) -> Json { scan_of("2026-12-01T00:00Z", episodes, last, to) }

    fn scan_of(from: &str, episodes: u64, last: &str, to: &str) -> Json {
        json::parse(&format!(r#"{{"period":{{"from":"{from}","to":"{to}"}},"failures":[
            {{"rule":"main-red","area":"ci","episodes":{episodes},"last":"{last}"}},
            {{"rule":"owner-again","area":"owner","episodes":9,"last":"{last}"}}]}}"#)).unwrap()
    }

    #[test]
    fn a_debt_opens_at_the_second_time_and_comes_back_with_the_failure() {
        let mut b = Book::new();
        assert!(update(&mut b, &scan(1, "2026-12-02T10:00Z", "2026-12-02T12:00Z")).is_empty());
        assert_eq!(update(&mut b, &scan(2, "2026-12-03T10:00Z", "2026-12-03T12:00Z")).len(), 1);
        assert_eq!(b.len(), 1, "the owner's complaint is not a rule's debt");
        let d = b.get_mut("main-red").unwrap();
        (d.state, d.paid) = ("paid".into(), "2026-12-04T00:00Z".into());
        // Two quiet days prove nothing yet.
        assert!(update(&mut b, &scan(2, "2026-12-03T10:00Z", "2026-12-06T00:00Z")).is_empty());
        assert_eq!(b["main-red"].state, "paid");
        // Nor does a scan that begins after the repair, or one that does not say where it begins.
        for from in ["2026-12-06T00:00Z", "-"] {
            assert!(update(&mut b, &scan_of(from, 2, "2026-12-03T10:00Z", "2026-12-20T00:00Z")).is_empty());
        }
        assert_eq!(update(&mut b, &scan(2, "2026-12-03T10:00Z", "2026-12-07T00:00Z")).len(), 1);
        assert_eq!(b["main-red"].state, "closed");
        update(&mut b, &scan(3, "2026-12-09T00:00Z", "2026-12-09T01:00Z"));
        assert_eq!((b["main-red"].state.as_str(), b["main-red"].reopened), ("open", 1));
        assert_eq!(owed(&b).len(), 1);
    }

    #[test]
    fn the_book_survives_a_round_trip_and_a_broken_one_is_refused() {
        let p = std::env::temp_dir().join(format!("ga-debts-{}.tsv", std::process::id()));
        let mut b = Book::new();
        update(&mut b, &scan(4, "2026-12-03T10:00Z", "2026-12-03T12:00Z"));
        save(&p, &b).unwrap();
        assert_eq!(load(&p).unwrap(), b);
        fs::write(&p, "id\nhalf\ta line\n").unwrap();
        assert!(load(&p).is_err());
        fs::remove_file(&p).unwrap();
    }

    #[test]
    fn words_do_not_pay() {
        let mut b = Book::new();
        update(&mut b, &scan(4, "2026-12-03T10:00Z", "2026-12-03T12:00Z"));
        assert!(pay(&mut b, "main-red", Path::new("."), "HEAD", "not-a-commit", "tests/x.py").is_err());
        assert_eq!(b["main-red"].state, "open");
    }
}
