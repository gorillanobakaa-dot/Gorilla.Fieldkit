use crate::{git::{git, Result}, json, proof::Proof};
use std::{fs, path::Path};

// Failure evidence can only park a branch. A receipt never authorizes recycling.
#[allow(dead_code)]
pub fn failed(dir: &Path, tip: &str, release: &str) -> Result<Option<Proof>> {
    let common = git(dir, &["rev-parse", "--path-format=absolute", "--git-common-dir"])?;
    failed_in(dir, Path::new(common.trim()), tip, release)
}

pub fn failed_in(dir: &Path, common_dir: &Path, tip: &str, release: &str) -> Result<Option<Proof>> {
    let filename = format!("{tip}-{release}.json");
    let shared = common_dir.join("fieldkit/tidy/ports").join(&filename);
    let path = match shared.try_exists() {
        Ok(true) => shared,
        Ok(false) => dir.join("state/tidy/ports").join(filename),
        Err(e) => return Err(e.to_string()),
    };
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
