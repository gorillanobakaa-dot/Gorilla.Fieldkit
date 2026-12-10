//! The same answers as fieldkit/analytics/engine_py.py (tests/test_analytics.py reads this file too).
use gorilla_analytics::{extract, json};

#[test]
fn golden_cases_match() {
    let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/golden.jsonl")).unwrap();
    let mut n = 0;
    for line in text.lines().filter(|l| !l.trim().is_empty()) {
        let case = json::parse(line).unwrap();
        let i = case.get("in").unwrap();
        let strs = |k: &str| i.arr(k).iter().map(|x| x.as_str().to_string()).collect::<Vec<_>>();
        let v = extract::classify(i.str("excerpt"), &strs("annotations"), &strs("failed_steps"), i.str("job_name"));
        assert_eq!(v.kind, case.str("kind"), "kind of {}", line);
        assert_eq!(v.norm, case.str("norm"), "norm of {}", line);
        let tests: Vec<String> = case.arr("tests").iter().map(|x| x.as_str().to_string()).collect();
        assert_eq!(v.tests, tests, "tests of {}", line);
        assert_eq!(v.key, format!("c-{:016x}", extract::fnv1a(&format!("{}|{}", v.kind, v.norm))));
        n += 1;
    }
    assert_eq!(n, 11);
}

#[test]
fn threads_do_not_change_the_answer() {
    let mut lines = Vec::new();
    for i in 0..500 {
        lines.push(format!(
            "{{\"repo\":\"o/r{}\",\"run_id\":{},\"job_id\":{},\"created\":\"2026-12-{:02}\",\"excerpt\":\"FAILED tests/t.py::test_{} - E\",\"failed_steps\":[\"s\"]}}",
            i % 3, i, 1000 + i, 1 + i % 28, (b'a' + (i % 7) as u8) as char // letters: digits are normalized away
        ));
    }
    lines.push("not json".into());
    let one = gorilla_analytics::run(&lines, 1);
    let many = gorilla_analytics::run(&lines, 8);
    let a = json::to_string(&json::Value::Arr(gorilla_analytics::clusters_json(&one.0)));
    let b = json::to_string(&json::Value::Arr(gorilla_analytics::clusters_json(&many.0)));
    assert_eq!(a, b);
    assert_eq!(one.1, many.1);
    assert_eq!((one.2, many.2), (1, 1));
    assert_eq!(one.0.len(), 7);
}
