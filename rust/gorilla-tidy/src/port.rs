use crate::{git::Result, json, proof::Proof};
use std::{fs, path::Path};

// Failure evidence can only park a branch. A receipt never authorizes recycling.
pub fn failed(dir: &Path, tip: &str, release: &str) -> Result<Option<Proof>> {
    let path = dir
        .join("state/tidy/ports")
        .join(format!("{tip}-{release}.json"));
    let data = match fs::read_to_string(&path) {
        Ok(data) => data,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e.to_string()),
    };
    let receipt = json::parse(&data).map_err(|_| "invalid port evidence")?;
    if receipt.get("tip").s() != tip
        || receipt.get("release").s() != release
        || receipt.get("build").s() != "passed"
        || receipt.get("release_tests").s() != "failed"
        || receipt.get("evidence").s().is_empty()
    {
        return Err("incomplete port evidence".into());
    }
    let mut proof = Proof::new(
        "PORT-FAILED",
        format!(
            "tip={tip} release={release} {}",
            receipt.get("evidence").s()
        ),
    );
    proof.files = receipt
        .get("files")
        .arr()
        .iter()
        .map(|v| v.s().to_owned())
        .collect();
    if proof.files.is_empty() {
        return Err("port evidence lacks affected files".into());
    }
    proof.state = "PARKED".into();
    Ok(Some(proof))
}
