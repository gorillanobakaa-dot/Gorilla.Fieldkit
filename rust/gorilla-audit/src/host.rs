//! Host profile, calibration and the one limit on parallel work (proposal sections 5.3 to 5.5, phase P2).
//!
//! The machine facts and the per-volume measurements belong to gorilla-size (`machine.json`): they are read, never
//! written. The audit keeps its own file beside its runs, tied to the digest of that profile and to the CPU count, and
//! ignores it when either changed. Calibration measures the work the audit does in parallel (Git processes that only
//! read). Memory has one limit of its own: at most one worker per GiB of RAM that gorilla-size recorded (a read-only Git
//! process stays well under that), so a small machine never starts more processes than it can hold. Heat and live
//! memory pressure are handled by `fieldkit guard` and its governor.

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use crate::json::{parse, Json};
use crate::{deps, disp, git, js, run};

/// `--jobs N`: a ceiling for this call; 0 when not given.
static ASKED: AtomicUsize = AtomicUsize::new(0);

pub fn ask(jobs: usize) {
    ASKED.store(jobs, Ordering::Relaxed);
}

fn logical() -> usize {
    std::thread::available_parallelism().map_or(2, |n| n.get())
}

/// gorilla-size's profile, where it saves it.
fn shared_path() -> PathBuf {
    let mut dir = deps::state_dir();
    dir.set_file_name("gorilla");
    dir.join("machine.json")
}

fn own_path() -> PathBuf {
    deps::state_dir().join("profile.json")
}

/// What a calibration is valid for.
fn fingerprint(shared: Option<&str>) -> String {
    run::sha256(format!("{} {} {} {}", std::env::consts::OS, std::env::consts::ARCH, logical(), shared.unwrap_or("")).as_bytes())
}

/// The machine facts only: gorilla-size measuring another disk does not change what the audit measured.
fn machine_of(shared: &str) -> Option<String> {
    let all = parse(shared).ok()?;
    let m = all.get("machine");
    let text = |key: &str| m.get(key).s().to_string();
    let number = |key: &str| m.get(key).num().unwrap_or(0.0);
    Some(format!(
        "{} {} {} {} {}",
        text("cpu"), number("logical"), number("perf_cores"), number("eff_cores"), number("ram_gib").round()
    ))
}

/// Workers the RAM allows: one per whole GiB, at least one; None when the RAM is not known.
fn memory_cap(shared: &str) -> Option<usize> {
    let gib = parse(shared).ok()?.get("machine").get("ram_gib").num()?;
    (gib > 0.0).then(|| (gib.floor() as usize).max(1))
}

fn current() -> (Option<String>, String) {
    let facts = fs::read_to_string(shared_path()).ok().and_then(|t| machine_of(&t));
    let print = fingerprint(facts.as_deref());
    (facts, print)
}

/// The calibrated worker count, when there is one for this machine.
fn calibrated(text: &str, print: &str) -> Option<usize> {
    let all: Json = parse(text).ok()?;
    if all.get("fingerprint").s() != print {
        return None;
    }
    all.get("workers").num().map(|n| n as usize).filter(|n| *n >= 1)
}

fn effective(asked: usize, calibrated: Option<usize>, logical: usize, memory: Option<usize>) -> (usize, &'static str) {
    let (mut base, mut from) = match calibrated {
        Some(n) => (n.min(logical), "calibration"),
        None => (logical.min(8), "default, not measured"),
    };
    if let Some(cap) = memory {
        if cap < base {
            (base, from) = (cap, "memory (1 per GiB of RAM)");
        }
    }
    if asked > 0 && asked < base {
        (asked, "--jobs")
    } else {
        (base, from)
    }
}

/// How many pieces of work run at once, and where that number comes from.
pub fn workers() -> (usize, &'static str) {
    let found = fs::read_to_string(own_path()).ok().and_then(|t| calibrated(&t, &current().1));
    let memory = fs::read_to_string(shared_path()).ok().and_then(|t| memory_cap(&t));
    effective(ASKED.load(Ordering::Relaxed), found, logical(), memory)
}

pub fn show() -> String {
    let (facts, _) = current();
    let (n, from) = workers();
    format!(
        "{{\"os\":{},\"arch\":{},\"logical_cpus\":{},\"shared_profile\":{{\"path\":{},\"machine\":{}}},\"calibration\":{{\"path\":{},\"measured\":{}}},\"workers\":{n},\"workers_from\":{}}}",
        js(std::env::consts::OS), js(std::env::consts::ARCH), logical(), js(&disp(&shared_path())),
        facts.map_or("null".into(), |f| js(&f)), js(&disp(&own_path())), from == "calibration", js(from)
    )
}

/// The fewest workers whose median is within 5 percent of the best: more is not worth it when the difference is noise.
fn choose(medians: &[(usize, f64)]) -> usize {
    let best = medians.iter().map(|m| m.1).fold(f64::INFINITY, f64::min);
    medians.iter().find(|m| m.1 <= best * 1.05).map_or(1, |m| m.0)
}

fn candidates(logical: usize) -> Vec<usize> {
    let mut all: Vec<usize> = [1, 2, 4, 8, 16, logical].into_iter().filter(|n| *n <= logical).collect();
    all.sort_unstable();
    all.dedup();
    all
}

/// Time the same 64 read-only Git calls with each worker count, three rounds in changing order, and keep the choice.
pub fn calibrate(repo: &Path) -> Result<String, String> {
    if git(repo, &["rev-parse", "--git-dir"]).is_none() {
        return Err(format!("{} is not a Git repository; give one with --repo", disp(repo)));
    }
    let calls: Vec<usize> = (0..64).collect();
    let once = |workers: usize| {
        let began = Instant::now();
        let ok = run::pool(&calls, workers, |at| {
            let args: &[&str] = match at % 3 {
                0 => &["status", "--porcelain=v2", "--branch"],
                1 => &["log", "-n", "200", "--format=%H%x09%s"],
                _ => &["for-each-ref", "--format=%(refname)%09%(objectname)"],
            };
            git(repo, args).is_some()
        });
        (began.elapsed().as_secs_f64(), ok.into_iter().all(|x| x))
    };
    let counts = candidates(logical());
    once(1); // the first read warms the file cache; it is not counted
    let mut times: Vec<Vec<f64>> = vec![Vec::new(); counts.len()];
    for round in 0..3 {
        for step in 0..counts.len() {
            let at = if round % 2 == 0 { step } else { counts.len() - 1 - step };
            let (seconds, ok) = once(counts[at]);
            if !ok {
                return Err("a Git call failed during calibration; nothing was saved".into());
            }
            times[at].push(seconds);
        }
    }
    let medians: Vec<(usize, f64)> = counts
        .iter()
        .zip(times)
        .map(|(n, mut t)| {
            t.sort_by(f64::total_cmp);
            (*n, t[1])
        })
        .collect();
    let text = format!(
        "{{\"fingerprint\":{},\"workload\":\"64 read-only git calls, warm file cache\",\"repository\":{},\"rounds\":3,\"medians_seconds\":{{{}}},\"workers\":{}}}",
        js(&current().1), js(&disp(repo)),
        medians.iter().map(|(n, s)| format!("\"{n}\":{s:.4}")).collect::<Vec<_>>().join(","), choose(&medians)
    );
    let path = own_path();
    fs::create_dir_all(deps::state_dir())
        .and_then(|()| fs::write(&path, &text))
        .map_err(|e| format!("cannot write {}: {e}", disp(&path)))?;
    Ok(text)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_fewest_workers_within_noise_win() {
        assert_eq!(choose(&[(1, 8.0), (2, 4.0), (4, 2.04), (8, 2.0), (12, 2.4)]), 4);
        assert_eq!(choose(&[(1, 1.0), (2, 1.5)]), 1);
        assert_eq!(candidates(12), [1, 2, 4, 8, 12]);
        assert_eq!(candidates(1), [1]);
    }

    #[test]
    fn a_calibration_of_another_machine_is_not_used_and_jobs_is_only_a_ceiling() {
        let saved = "{\"fingerprint\":\"here\",\"workers\":4}";
        assert_eq!(calibrated(saved, "here"), Some(4));
        assert_eq!((calibrated(saved, "elsewhere"), calibrated("damaged", "here")), (None, None));
        assert_eq!(effective(0, Some(4), 12, None), (4, "calibration"));
        assert_eq!(effective(2, Some(4), 12, None), (2, "--jobs"));
        assert_eq!(effective(64, None, 12, None), (8, "default, not measured"));
        assert_ne!(fingerprint(Some("a")), fingerprint(Some("b")));
    }

    #[test]
    fn a_small_machine_gets_no_more_workers_than_its_ram_holds() {
        let small = "{\"machine\":{\"logical\":4,\"ram_gib\":3.8}}";
        assert_eq!(memory_cap(small), Some(3));
        assert_eq!(memory_cap("{\"machine\":{\"ram_gib\":0.5}}"), Some(1));
        assert_eq!(memory_cap("{\"machine\":{}}"), None);
        assert_eq!(memory_cap("not json"), None);
        assert_eq!(effective(0, Some(8), 12, Some(3)), (3, "memory (1 per GiB of RAM)"));
        assert_eq!(effective(0, None, 12, Some(63)), (8, "default, not measured"));
        assert_eq!(effective(2, Some(8), 12, Some(3)), (2, "--jobs"));
    }

    #[test]
    fn only_the_machine_facts_of_the_shared_profile_count() {
        let one = "{\"machine\":{\"cpu\":\"x\",\"logical\":12,\"ram_gib\":63.7},\"volumes\":{}}";
        let more = "{\"machine\":{\"cpu\":\"x\",\"logical\":12,\"ram_gib\":63.7},\"volumes\":{\"A\":{\"threads\":4}}}";
        assert_eq!(machine_of(one), machine_of(more));
        assert_eq!(machine_of("not json"), None);
    }
}

/// How many files are read at once, and why. One sequential reader on a spinning disk (parallel reads make its head
/// run back and forth); parallel chunks only where gorilla-size's profile says SSD or NVMe. No profile: one reader.
pub fn readers() -> (usize, String) {
    let kind = fs::read_to_string(shared_path()).ok().and_then(|t| parse(&t).ok()).map(|j| disks_kind(&j.get("disks").dump().to_lowercase()));
    match kind {
        Some("hdd") => (1, "HDD: one sequential reader".into()),
        Some("ssd") => (workers().0, "SSD/NVMe: parallel readers".into()),
        _ => (1, "disk kind not in the machine profile: one sequential reader".into()),
    }
}

fn disks_kind(disks: &str) -> &'static str {
    if ["hdd", "rotational", "spinning"].iter().any(|k| disks.contains(k)) { "hdd" }
    else if ["nvme", "ssd"].iter().any(|k| disks.contains(k)) { "ssd" }
    else { "unknown" }
}

#[cfg(test)]
mod reader_tests {
    use super::disks_kind;

    #[test]
    fn a_spinning_disk_anywhere_means_one_reader() {
        assert_eq!(disks_kind("[{\"kind\":\"nvme\"},{\"kind\":\"hdd\"}]"), "hdd");
        assert_eq!(disks_kind("[{\"kind\":\"ssd\"}]"), "ssd");
        assert_eq!(disks_kind("null"), "unknown");
    }
}
