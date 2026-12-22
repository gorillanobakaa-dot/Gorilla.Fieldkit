//! G17.29 wave 4, group 7: rotate config [--local FILE] | rotate cfg-for-source SOURCE [--local FILE], each answering the
//! same as config() and cfg_for_source() of fieldkit/tokens/rotate.py: the rotate settings of this machine (the "rotate"
//! block of fieldkit.local.json, named with --local) laid over the defaults, then the agent's own window from
//! surfaces.yaml. They read; they write nothing. A file that cannot be read leaves the defaults (the rule never goes off).

use crate::json::{self, Json};
use crate::rotate_w4e::agent_rule;

pub const ROTATE_W4H_HELP: &str = "rotate config [--local FILE] | rotate cfg-for-source SOURCE [--local FILE] (JSON out)";
pub const VERBS: [&str; 2] = ["config", "cfg-for-source"];

fn n(x: f64) -> Json { Json::Num(x) }

pub fn defaults() -> Vec<(String, Json)> {
    let o = |k: &str, v: Json| (k.to_string(), v);
    vec![o("ctx_warn", n(120_000.0)), o("ctx_rotate", n(150_000.0)), o("usd_warn", n(40.0)), o("usd_rotate", n(75.0)), o("hours", n(24.0)),
         o("idle_minutes", n(60.0)), o("finished_hours", n(72.0)), o("max_rotations", n(5.0)), o("hook_every_s", n(60.0)), o("window", n(200_000.0)),
         o("windows", Json::Obj(vec![])), o("ctx_warn_frac", n(0.6)), o("ctx_rotate_frac", n(0.75))]
}

fn put(o: &mut Vec<(String, Json)>, k: &str, v: Json) {
    match o.iter_mut().find(|(a, _)| a == k) { Some(e) => e.1 = v, None => o.push((k.to_string(), v)) }
}
fn has(o: &[(String, Json)], k: &str) -> bool { o.iter().any(|(a, _)| a == k) }
fn val<'a>(o: &'a [(String, Json)], k: &str) -> Json { o.iter().find(|(a, _)| a == k).map(|(_, v)| v.clone()).unwrap_or(Json::Null) }
/// the agent names of surfaces.yaml (SOURCE_DEFAULTS): those the table lists
fn agent_names() -> Vec<String> {
    let mut v = Vec::new();
    let mut in_agents = false;
    for raw in crate::rotate_w4::SURFACES.lines() {
        if raw.trim().is_empty() || raw.trim_start().starts_with('#') { continue; }
        let ind = raw.len() - raw.trim_start().len();
        let line = raw.trim();
        if ind == 0 { in_agents = line == "agents:"; }
        else if in_agents && ind == 2 && line.ends_with(':') { v.push(line.trim_end_matches(':').to_string()); }
    }
    v
}

pub fn config(local: Option<&str>) -> Json {
    let mut cfg = defaults();
    let raw = local.and_then(|f| std::fs::read(f).ok()).and_then(|b| json::parse(String::from_utf8_lossy(&b).trim_start_matches('\u{feff}')).ok());
    if let Some(root) = raw {
        let r = root.get("rotate");
        if let Json::Obj(items) = r {
            let d = defaults();
            for (k, v) in items { if has(&d, k) { put(&mut cfg, k, v.clone()); } }
            for src in agent_names() { if let Json::Obj(_) = r.get(&src) { put(&mut cfg, &src, r.get(&src).clone()); } }
        }
    }
    Json::Obj(cfg)
}

pub fn cfg_for_source(source: &str, cfg: &Json) -> Json {
    let mut base = defaults();
    if let Json::Obj(c) = cfg { for (k, v) in c { put(&mut base, k, v.clone()); } }
    let src = source.trim().to_lowercase();
    let mut src_def: Vec<(&str, Json)> = Vec::new();
    for k in ["window", "windows"] { if let Some(v) = agent_rule(&src, k) { src_def.push((k, v)); } }
    if src_def.is_empty() { return Json::Obj(base); }
    let d = defaults();
    for (k, v) in src_def {
        if !has(&base, k) || val(&base, k).dump() == val(&d, k).dump() { put(&mut base, k, v); }
    }
    if let Json::Obj(ov) = val(&base, &src) {
        let d = defaults();
        for (k, v) in ov { if has(&d, &k) { put(&mut base, &k, v); } }
    }
    Json::Obj(base)
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let local = a.iter().position(|x| x == "--local").and_then(|i| a.get(i + 1)).cloned();
    let pos: Vec<&String> = a.iter().enumerate().filter(|(i, x)| !x.starts_with("--") && !(*i > 0 && a[*i - 1] == "--local")).map(|(_, x)| x).collect();
    let cfg = config(local.as_deref());
    if verb == "config" { println!("{}", cfg.dump()); } else { println!("{}", cfg_for_source(pos.first().map(|s| s.as_str()).unwrap_or(""), &cfg).dump()); }
    Some(Ok(0))
}
