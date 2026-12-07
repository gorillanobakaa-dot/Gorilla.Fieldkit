//! What a Cargo.toml needs from the disk, the way Cargo reads it. A dependency table names a folder; a target table
//! names a source file. A crate with `.cargo-checksum.json` is a vendored copy: Cargo takes its dependencies from the
//! vendor folder by name, and its package may come without examples, benches and tests.

use std::path::Path;

use crate::noise::LeftOut;

#[derive(Default, Debug, PartialEq)]
pub struct Link {
    pub to: String,
    /// "dependency", or the target table: lib, bin, example, test, bench.
    pub table: String,
    pub package: String,
    /// The dependency is not needed for every build: optional, for development, or for one platform.
    pub sometimes: bool,
}

/// The value of `key = ...` in a line or an inline table; the key is matched whole.
fn value<'a>(line: &'a str, key: &str) -> Option<&'a str> {
    line.match_indices(key).find_map(|(at, _)| {
        let whole = !line[..at].ends_with(|c: char| c.is_alphanumeric() || c == '_' || c == '-');
        line[at + key.len()..].trim_start().strip_prefix('=').filter(|_| whole).map(str::trim_start)
    })
}

fn text(line: &str, key: &str) -> Option<String> {
    let rest = value(line, key)?;
    let quote = rest.chars().next().filter(|c| *c == '"' || *c == '\'')?;
    rest[1..].split_once(quote).map(|(v, _)| v.to_string())
}

pub fn links(manifest: &str) -> Vec<Link> {
    let mut out = Vec::new();
    let mut header = String::new();
    let mut entry = Link::default(); // the table form: [dependencies.name]
    for line in manifest.lines().map(str::trim).filter(|l| !l.starts_with('#')) {
        if line.starts_with('[') {
            if !entry.to.is_empty() {
                out.push(std::mem::take(&mut entry));
            }
            header = line.split(" #").next().unwrap_or("").trim_matches(|c| c == '[' || c == ']' || c == ' ').to_string();
            entry = Link::default();
        }
        let of_dependencies = header.rfind("dependencies").map(|at| &header[at + "dependencies".len()..]);
        let patched = header.starts_with("patch.") || header == "replace";
        let sometimes = header.starts_with("target.") || header.contains("dev-dependencies") || header.contains("dev_dependencies");
        if line.starts_with('[') {
            if let Some(name) = of_dependencies.and_then(|r| r.strip_prefix('.')) {
                entry = Link { to: String::new(), table: "dependency".into(), package: name.trim_matches('"').into(), sometimes };
            }
            continue;
        }
        if ["lib", "bin", "example", "test", "bench"].contains(&header.as_str()) {
            out.extend(text(line, "path").map(|to| Link { to, table: header.clone(), ..Link::default() }));
        } else if of_dependencies == Some("") || patched {
            let name = line.split(['=', '.']).next().unwrap_or("").trim().trim_matches('"').to_string();
            let optional = value(line, "optional").is_some_and(|v| v.starts_with("true"));
            out.extend(text(line, "path").map(|to| Link {
                to,
                table: "dependency".into(),
                package: text(line, "package").unwrap_or(name),
                sometimes: sometimes || optional,
            }));
        } else if of_dependencies.is_some() {
            if let Some(to) = text(line, "path") {
                entry.to = to;
            }
            if let Some(package) = text(line, "package") {
                entry.package = package;
            }
            entry.sometimes |= value(line, "optional").is_some_and(|v| v.starts_with("true"));
        }
    }
    if !entry.to.is_empty() {
        out.push(entry);
    }
    out
}

/// The vendor folder has the package, as `name` or `name-version`.
fn vendored(folder: &Path, package: &str) -> bool {
    let named = |n: &str| n.strip_prefix(package).is_some_and(|rest| {
        rest.is_empty() || rest.strip_prefix('-').is_some_and(|v| v.starts_with(|c: char| c.is_ascii_digit()))
    });
    std::fs::read_dir(folder).is_ok_and(|entries| {
        entries.flatten().any(|e| named(&e.file_name().to_string_lossy()) && e.path().join("Cargo.toml").is_file())
    })
}

/// The links of one manifest that are really missing; `at` is the manifest file.
pub fn missing(at: &Path, manifest: &str, left: &mut LeftOut) -> Vec<(String, bool)> {
    let folder = at.parent().unwrap_or(Path::new("."));
    let copy = folder.join(".cargo-checksum.json").is_file();
    links(manifest).into_iter().map(|link| {
        if folder.join(&link.to).exists() {
            return (link.to, true);
        }
        if !copy {
            return (link.to, false);
        }
        let what = format!("{} {}", at.display(), link.to);
        if link.table == "dependency" {
            if folder.parent().is_some_and(|up| vendored(up, &link.package)) {
                return (link.to, true);
            }
            if link.sometimes {
                left.add("a vendored crate names it for some builds only, and Cargo takes it from the vendor folder", &what);
                return (link.to, true);
            }
        } else if ["example", "test", "bench"].contains(&link.table.as_str()) {
            left.add("a vendored crate comes without its examples, tests and benches", &what);
            return (link.to, true);
        }
        (link.to, false)
    }).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    const MANIFEST: &str = r#"
[package]
name = "a"
[lib]
path = "src/lib.rs"
[[example]]
name = "e"
path = "examples/e.rs"
[dependencies]
gone = { path = "../gone" }
there = { version = "1", path = "platform/there" }
[dev-dependencies.helper]
version = "1"
path = "../helper"
[target.'cfg(unix)'.dependencies.unix-only]
path = "deps/unix"
[features]
path = []
"#;

    #[test]
    fn each_table_is_read_as_cargo_reads_it() {
        let got: Vec<(String, String, bool)> = links(MANIFEST).into_iter().map(|l| (l.to, l.table, l.sometimes)).collect();
        let want = [("src/lib.rs", "lib", false), ("examples/e.rs", "example", false), ("../gone", "dependency", false),
                    ("platform/there", "dependency", false), ("../helper", "dependency", true), ("deps/unix", "dependency", true)];
        assert_eq!(got, want.map(|(a, b, c)| (a.to_string(), b.to_string(), c)));
    }

    #[test]
    fn a_vendored_crate_needs_less_and_what_is_really_missing_is_found() {
        let root = std::env::temp_dir().join(format!("ga-cargo-{}", std::process::id()));
        let own = root.join("a");
        std::fs::create_dir_all(own.join("src")).unwrap();
        std::fs::create_dir_all(root.join("there-1.2.0")).unwrap();
        std::fs::write(root.join("there-1.2.0/Cargo.toml"), "").unwrap();
        std::fs::write(own.join("src/lib.rs"), "").unwrap();
        let gone = |copy: bool| {
            if copy {
                std::fs::write(own.join(".cargo-checksum.json"), "{}").unwrap();
            }
            let mut left = LeftOut::default();
            let found = missing(&own.join("Cargo.toml"), MANIFEST, &mut left);
            found.into_iter().filter(|f| !f.1).map(|f| f.0).collect::<Vec<_>>()
        };
        // A crate of one's own: everything that is not there is missing.
        assert_eq!(gone(false), ["examples/e.rs", "../gone", "platform/there", "../helper", "deps/unix"]);
        // A vendored copy: only the dependency that every build needs and the vendor folder does not have.
        assert_eq!(gone(true), ["../gone"]);
        let _ = std::fs::remove_dir_all(&root);
    }
}
