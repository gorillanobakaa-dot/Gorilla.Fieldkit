//! Gorilla.Analytics, the local stage: read failed CI jobs (one JSON object per line), classify each one on every
//! core, group them into clusters across repositories, and write the clusters. No network, no tokens.

pub mod extract;
pub mod json;
pub mod machine;

use json::Value;
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// One failed job, as the collector writes it (fieldkit/analytics/collect.py).
#[derive(Debug, Clone, Default)]
pub struct Job {
    pub repo: String,
    pub run_id: String,
    pub job_id: String,
    pub workflow: String,
    pub job_name: String,
    pub branch: String,
    pub pr: String,
    pub created: String,
    pub url: String,
    pub failed_steps: Vec<String>,
    pub annotations: Vec<String>,
    pub excerpt: String,
}

pub fn job_from(v: &Value) -> Job {
    let strs = |k: &str| v.arr(k).iter().map(|x| x.as_str().to_string()).collect::<Vec<_>>();
    let anns = v
        .arr("annotations")
        .iter()
        .map(|a| match a {
            Value::Str(s) => s.clone(),
            _ => {
                let (t, m) = (a.str("title"), a.str("message"));
                if t.is_empty() { m.to_string() } else { format!("{}\n{}", m, t) }
            }
        })
        .collect();
    Job {
        repo: v.str("repo").into(),
        run_id: v.id("run_id"),
        job_id: v.id("job_id"),
        workflow: v.str("workflow").into(),
        job_name: v.str("job_name").into(),
        branch: v.str("branch").into(),
        pr: v.id("pr"),
        created: v.str("created").into(),
        url: v.str("url").into(),
        failed_steps: strs("failed_steps"),
        annotations: anns,
        excerpt: v.str("excerpt").into(),
    }
}

#[derive(Debug, Clone)]
pub struct Classified {
    pub job: Job,
    pub verdict: extract::Verdict,
}

#[derive(Debug, Default, Clone)]
pub struct Cluster {
    pub key: String,
    pub kind: &'static str,
    pub norm: String,
    pub count: usize,
    pub runs: BTreeSet<(String, String)>,
    pub repos: BTreeMap<String, usize>,
    pub workflows: BTreeMap<String, usize>,
    pub steps: BTreeMap<String, usize>,
    pub tests: BTreeMap<String, usize>,
    pub first: String,
    pub last: String,
    pub samples: Vec<(String, String, Job, String)>, // (created, job id, job, error line), earliest first, at most 3
}

fn bump(m: &mut BTreeMap<String, usize>, k: &str, n: usize) {
    if !k.is_empty() {
        *m.entry(k.to_string()).or_insert(0) += n;
    }
}

impl Cluster {
    fn add(&mut self, c: &Classified) {
        let v = &c.verdict;
        if self.count == 0 {
            self.key = v.key.clone();
            self.kind = v.kind;
            self.norm = v.norm.clone();
        }
        self.count += 1;
        self.runs.insert((c.job.repo.clone(), c.job.run_id.clone()));
        bump(&mut self.repos, &c.job.repo, 1);
        bump(&mut self.workflows, &c.job.workflow, 1);
        for s in &c.job.failed_steps {
            bump(&mut self.steps, s, 1);
        }
        for t in &v.tests {
            bump(&mut self.tests, t, 1);
        }
        if self.first.is_empty() || c.job.created < self.first {
            self.first = c.job.created.clone();
        }
        if c.job.created > self.last {
            self.last = c.job.created.clone();
        }
        self.samples.push((c.job.created.clone(), c.job.job_id.clone(), c.job.clone(), v.line.clone()));
        self.trim();
    }
    pub fn merge(&mut self, o: Cluster) {
        if self.count == 0 {
            *self = o;
            return;
        }
        self.count += o.count;
        self.runs.extend(o.runs);
        for (src, dst) in [(o.repos, &mut self.repos), (o.workflows, &mut self.workflows), (o.steps, &mut self.steps),
                           (o.tests, &mut self.tests)] {
            for (k, n) in src {
                bump(dst, &k, n);
            }
        }
        if o.first < self.first {
            self.first = o.first;
        }
        if o.last > self.last {
            self.last = o.last;
        }
        self.samples.extend(o.samples);
        self.trim();
    }
    fn trim(&mut self) {
        self.samples.sort_by(|a, b| (&a.0, &a.1).cmp(&(&b.0, &b.1)));
        self.samples.truncate(3);
    }
}

/// Classify and cluster `lines` (one JSON job per line) on `threads` threads. Bad lines are counted, not fatal.
/// The result does not depend on the number of threads.
pub fn run(lines: &[String], threads: usize) -> (HashMap<String, Cluster>, Vec<(String, String, String)>, usize) {
    let threads = threads.max(1);
    let chunk = (lines.len() + threads - 1) / threads.max(1);
    let parts: Vec<(HashMap<String, Cluster>, Vec<(String, String, String)>, usize)> = std::thread::scope(|s| {
        #[allow(clippy::needless_collect)] // every thread starts before the first join; without the list they run one by one
        let handles: Vec<_> = lines
            .chunks(chunk.max(1))
            .map(|part| {
                s.spawn(move || {
                    let mut clusters: HashMap<String, Cluster> = HashMap::new();
                    let mut jobs = Vec::new();
                    let mut bad = 0usize;
                    for line in part {
                        if line.trim().is_empty() {
                            continue;
                        }
                        let v = match json::parse(line) {
                            Ok(v) => v,
                            Err(_) => {
                                bad += 1;
                                continue;
                            }
                        };
                        // A record this program has a fault with is counted as bad; the other thousands still count.
                        let Ok((job, verdict)) = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                            let job = job_from(&v);
                            let verdict = extract::classify(&job.excerpt, &job.annotations, &job.failed_steps, &job.job_name);
                            (job, verdict)
                        })) else {
                            bad += 1;
                            continue;
                        };
                        jobs.push((job.repo.clone(), job.job_id.clone(), verdict.key.clone()));
                        let c = Classified { job, verdict };
                        clusters.entry(c.verdict.key.clone()).or_default().add(&c);
                    }
                    (clusters, jobs, bad)
                })
            })
            .collect();
        handles.into_iter().map(|h| h.join().expect("a worker thread panicked")).collect()
    });
    let mut all: HashMap<String, Cluster> = HashMap::new();
    let mut jobs = Vec::new();
    let mut bad = 0;
    for (cs, js, b) in parts {
        for (k, c) in cs {
            all.entry(k).or_default().merge(c);
        }
        jobs.extend(js);
        bad += b;
    }
    jobs.sort();
    (all, jobs, bad)
}

fn top(m: &BTreeMap<String, usize>, most: usize) -> Value {
    let mut v: Vec<(&String, &usize)> = m.iter().collect();
    v.sort_by(|a, b| b.1.cmp(a.1).then(a.0.cmp(b.0)));
    Value::Obj(v.into_iter().take(most).map(|(k, n)| (k.clone(), Value::Num(*n as f64))).collect())
}

/// Clusters, most jobs first (then by key), as the JSON the Python front reads.
pub fn clusters_json(all: &HashMap<String, Cluster>) -> Vec<Value> {
    let mut cs: Vec<&Cluster> = all.values().collect();
    cs.sort_by(|a, b| b.count.cmp(&a.count).then(a.key.cmp(&b.key)));
    let s = |x: &str| Value::Str(x.to_string());
    cs.into_iter()
        .map(|c| {
            Value::Obj(vec![
                ("key".into(), s(&c.key)),
                ("kind".into(), s(c.kind)),
                ("norm".into(), s(&c.norm)),
                ("jobs".into(), Value::Num(c.count as f64)),
                ("runs".into(), Value::Num(c.runs.len() as f64)),
                ("repos".into(), top(&c.repos, 50)),
                ("workflows".into(), top(&c.workflows, 10)),
                ("steps".into(), top(&c.steps, 10)),
                ("tests".into(), top(&c.tests, 10)),
                ("first_seen".into(), s(&c.first)),
                ("last_seen".into(), s(&c.last)),
                (
                    "samples".into(),
                    Value::Arr(
                        c.samples
                            .iter()
                            .map(|(created, _, j, line)| {
                                let tail: String = {
                                    let lines: Vec<&str> = j.excerpt.lines().collect();
                                    let from = lines.len().saturating_sub(40);
                                    lines[from..].join("\n")
                                };
                                Value::Obj(vec![
                                    ("repo".into(), s(&j.repo)),
                                    ("run_id".into(), s(&j.run_id)),
                                    ("job_id".into(), s(&j.job_id)),
                                    ("job_name".into(), s(&j.job_name)),
                                    ("workflow".into(), s(&j.workflow)),
                                    ("branch".into(), s(&j.branch)),
                                    ("pr".into(), s(&j.pr)),
                                    ("created".into(), s(created)),
                                    ("url".into(), s(&j.url)),
                                    ("line".into(), s(line)),
                                    ("annotations".into(), Value::Arr(j.annotations.iter().map(|a| s(a)).collect())),
                                    ("excerpt_tail".into(), s(&tail)),
                                ])
                            })
                            .collect(),
                    ),
                ),
            ])
        })
        .collect()
}
