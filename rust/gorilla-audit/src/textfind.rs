//! Which of many short texts appear in the files of a commit: one pass over each file (Aho-Corasick), whatever the
//! number of texts. `git grep` with several hundred patterns did not finish in 10 minutes on a repository of 4,200
//! files. The files are read from Git's store with one `git cat-file --batch`: no filter or hook of the project runs.

use std::collections::{BTreeSet, HashMap, VecDeque};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::Path;
use std::process::Stdio;

use crate::proc;

#[derive(Default)]
struct Node {
    next: Vec<(u8, usize)>,
    fail: usize,
    /// The texts that end here, those of the shorter suffixes too.
    ends: Vec<usize>,
}

pub struct Finder {
    nodes: Vec<Node>,
}

impl Finder {
    fn step(&self, at: usize, byte: u8) -> Option<usize> {
        self.nodes[at].next.iter().find(|(b, _)| *b == byte).map(|(_, to)| *to)
    }

    pub fn new(texts: &[&str]) -> Finder {
        let mut finder = Finder { nodes: vec![Node::default()] };
        for (number, text) in texts.iter().enumerate() {
            let mut at = 0;
            for &byte in text.as_bytes() {
                at = match finder.step(at, byte) {
                    Some(to) => to,
                    None => {
                        finder.nodes.push(Node::default());
                        let to = finder.nodes.len() - 1;
                        finder.nodes[at].next.push((byte, to));
                        to
                    }
                };
            }
            if at != 0 {
                finder.nodes[at].ends.push(number);
            }
        }
        let mut queue: VecDeque<usize> = finder.nodes[0].next.iter().map(|(_, to)| *to).collect();
        while let Some(at) = queue.pop_front() {
            for (byte, to) in finder.nodes[at].next.clone() {
                let mut back = finder.nodes[at].fail;
                while back != 0 && finder.step(back, byte).is_none() {
                    back = finder.nodes[back].fail;
                }
                let fail = finder.step(back, byte).unwrap_or(0);
                finder.nodes[to].fail = fail;
                let shorter = finder.nodes[fail].ends.clone();
                finder.nodes[to].ends.extend(shorter);
                queue.push_back(to);
            }
        }
        finder
    }

    pub fn scan(&self, data: &[u8], seen: &mut BTreeSet<usize>) {
        let mut at = 0;
        for &byte in data {
            while at != 0 && self.step(at, byte).is_none() {
                at = self.nodes[at].fail;
            }
            at = self.step(at, byte).unwrap_or(0);
            seen.extend(self.nodes[at].ends.iter().copied());
        }
    }
}

/// One search over many repositories: a file content (blob) that two of them have is read once. Copies of a large
/// source tree made the requirements stage take 15 of 20 minutes.
pub struct Search {
    finder: Finder,
    /// blob ID -> the texts in it
    known: HashMap<String, Vec<usize>>,
}

impl Search {
    pub fn new(texts: &[&str]) -> Search {
        Search { finder: Finder::new(texts), known: HashMap::new() }
    }

    /// The texts that are in a file of HEAD. Binary files are left out, as `git grep -I` does. None: not read.
    pub fn in_head(&mut self, repo: &Path) -> Option<BTreeSet<usize>> {
    let git = || {
        let mut command = proc::command("git");
        command.arg("-C").arg(repo).args(["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]);
        command
    };
    let tree = git().args(["ls-tree", "-r", "-z", "HEAD"]).stdin(Stdio::null()).output().ok().filter(|o| o.status.success())?;
    let listed = String::from_utf8_lossy(&tree.stdout);
    let mut seen = BTreeSet::new();
    let mut new = BTreeSet::new();
    for entry in listed.split('\0') {
        let mut fields = entry.split_whitespace();
        let (Some(_mode), Some("blob"), Some(id)) = (fields.next(), fields.next(), fields.next()) else { continue };
        match self.known.get(id) {
            Some(hits) => seen.extend(hits.iter().copied()),
            None => {
                new.insert(id);
            }
        }
    }
    let ids: String = new.iter().map(|id| format!("{id}\n")).collect();
    let mut child = git().args(["cat-file", "--batch"]).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().ok()?;
    let mut to = child.stdin.take()?;
    let writer = std::thread::spawn(move || to.write_all(ids.as_bytes()));
    let mut from = BufReader::new(child.stdout.take()?);
    let (mut head, mut data) = (String::new(), Vec::new());
    loop {
        head.clear();
        if from.read_line(&mut head).ok()? == 0 {
            break;
        }
        // "ID blob SIZE", or "ID missing" (a partial clone).
        let Some(size) = head.split_whitespace().nth(2).and_then(|s| s.parse::<usize>().ok()) else { continue };
        data.resize(size + 1, 0); // the object and the line end after it
        from.read_exact(&mut data).ok()?;
        let body = &data[..size];
        let mut hits = BTreeSet::new();
        if !body.iter().take(8000).any(|&b| b == 0) {
            self.finder.scan(body, &mut hits);
        }
        seen.extend(hits.iter().copied());
        let id = head.split_whitespace().next().unwrap_or("").to_string();
        self.known.insert(id, hits.into_iter().collect());
    }
    let _ = writer.join();
    child.wait().ok().filter(|status| status.success())?;
    Some(seen)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_text_is_found_also_inside_another() {
        let texts = ["refs_present", "present", "ref", "absent_name", "she", "he", "hers"];
        let finder = Finder::new(&texts);
        let mut seen = BTreeSet::new();
        finder.scan(b"fn refs_present() // ushers", &mut seen);
        assert_eq!(seen, BTreeSet::from([0, 1, 2, 4, 5, 6]));
        let mut none = BTreeSet::new();
        finder.scan(b"absent_nam e", &mut none);
        assert!(none.is_empty(), "{none:?}");
    }
}
