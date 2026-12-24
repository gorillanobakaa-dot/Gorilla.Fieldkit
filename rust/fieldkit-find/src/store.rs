//! Where the words and the records of an open list are: built in memory from the text, or read from a prepared index
//! (see `image.rs`). The ranking is the same code for both.
use crate::Record;
use std::borrow::Cow;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::ops::Range;
use std::sync::{Arc, OnceLock};

/// One thing that has a word, and how much the word says about it.
#[repr(C)]
#[derive(Clone, Copy)]
pub(crate) struct Posting {
    pub id: u32,
    pub weight: u32,
}

/// The bytes of a prepared index: mapped from its file, or held in memory.
pub trait Bytes: Send + Sync {
    fn bytes(&self) -> &[u8];
}

pub(crate) type Data = Arc<dyn Bytes>;

/// A place in the bytes of an index, found once: a search asks thousands of times.
#[derive(Clone)]
pub(crate) struct Part<T: 'static> {
    /// Keeps the bytes where they are for as long as `at` is used.
    _data: Data,
    at: *const [T],
}

// SAFETY: the bytes are only read, and `Bytes` is Send and Sync.
unsafe impl<T: Sync> Send for Part<T> {}
unsafe impl<T: Sync> Sync for Part<T> {}

impl<T> Part<T> {
    pub fn slice(&self) -> &[T] {
        // SAFETY: `at` points into `_data`, which never changes and lives as long as `self`.
        unsafe { &*self.at }
    }
}

impl Part<u8> {
    /// Nothing when the place is outside the bytes.
    pub fn bytes(data: &Data, at: Range<usize>) -> Self {
        let found: *const [u8] = data.bytes().get(at).unwrap_or_default();
        Part { _data: data.clone(), at: found }
    }
}

impl Part<u32> {
    /// Nothing when the place is not whole, aligned numbers.
    pub fn numbers(data: &Data, at: Range<usize>) -> Self {
        let bytes = data.bytes().get(at).unwrap_or_default();
        // SAFETY: every u32 is a valid value, and `align_to` only gives the aligned middle.
        let (before, middle, after) = unsafe { bytes.align_to::<u32>() };
        let found: *const [u32] = if before.is_empty() && after.is_empty() { middle } else { &[] };
        Part { _data: data.clone(), at: found }
    }
}

/// Keys in byte order, each with a run of numbers.
#[derive(Clone)]
pub(crate) struct Table {
    pub key_ends: Part<u32>,
    pub keys: Part<u8>,
    pub value_ends: Part<u32>,
    pub values: Part<u32>,
}

fn run(ends: &[u32], at: usize) -> Range<usize> {
    let from = at.checked_sub(1).and_then(|before| ends.get(before)).map_or(0, |&end| end as usize);
    from..ends.get(at).map_or(from, |&end| end as usize)
}

impl Table {
    pub fn len(&self) -> usize {
        self.key_ends.slice().len()
    }

    pub fn key(&self, at: usize) -> &[u8] {
        self.keys.slice().get(run(self.key_ends.slice(), at)).unwrap_or_default()
    }

    pub fn text(&self, at: usize) -> &str {
        std::str::from_utf8(self.key(at)).unwrap_or_default()
    }

    pub fn values(&self, at: usize) -> &[u32] {
        self.values.slice().get(run(self.value_ends.slice(), at)).unwrap_or_default()
    }

    /// The first key that is not before `key`.
    pub fn from(&self, key: &str) -> usize {
        let (mut low, mut high) = (0, self.len());
        while low < high {
            let middle = (low + high) / 2;
            if self.key(middle) < key.as_bytes() {
                low = middle + 1;
            } else {
                high = middle;
            }
        }
        low
    }

    pub fn find(&self, key: &str) -> Option<usize> {
        let at = self.from(key);
        (at < self.len() && self.key(at) == key.as_bytes()).then_some(at)
    }

    pub fn postings(&self, at: usize) -> &[Posting] {
        let values = self.values(at);
        // SAFETY: `Posting` is two u32 in a row, and an odd last number is left out.
        unsafe { std::slice::from_raw_parts(values.as_ptr().cast(), values.len() / 2) }
    }
}

/// The words of one language.
#[allow(clippy::large_enum_variant)] // a handful live at once; a box would cost a jump on every lookup
pub(crate) enum Words {
    Built {
        exact: HashMap<String, Vec<u32>>,
        words: BTreeMap<String, Vec<Posting>>,
        spellings: HashMap<String, Vec<String>>,
    },
    /// `spellings` holds the places of its words in `words`.
    Prepared { exact: Table, words: Table, spellings: Table },
    /// Several parts as one, each with the place its first thing has among all of them.
    Many(Vec<(u32, Words)>),
}

type Found<'a> = Box<dyn Iterator<Item = (&'a str, Cow<'a, [Posting]>)> + 'a>;

/// The runs of the parts as one run, with each thing at its place among all of them.
fn together<'a>(runs: impl Iterator<Item = (u32, Cow<'a, [Posting]>)>) -> Cow<'a, [Posting]> {
    let mut all = Vec::new();
    let mut first = None;
    for (base, run) in runs {
        if base == 0 && all.is_empty() && first.is_none() {
            first = Some(run);
            continue;
        }
        all.extend(first.take().iter().flat_map(|run| run.iter().copied()));
        all.extend(run.iter().map(|hit| Posting { id: hit.id + base, weight: hit.weight }));
    }
    first.unwrap_or(Cow::Owned(all))
}

impl Default for Words {
    fn default() -> Self {
        Words::Built { exact: HashMap::new(), words: BTreeMap::new(), spellings: HashMap::new() }
    }
}

impl Words {
    pub fn exact(&self, phrase: &str) -> Cow<'_, [u32]> {
        match self {
            Words::Built { exact, .. } => Cow::Borrowed(exact.get(phrase).map_or(&[], Vec::as_slice)),
            Words::Prepared { exact, .. } => Cow::Borrowed(exact.find(phrase).map_or(&[], |at| exact.values(at))),
            Words::Many(parts) => Cow::Owned(
                parts.iter().flat_map(|(base, part)| part.exact(phrase).iter().map(|id| id + base).collect::<Vec<_>>()).collect(),
            ),
        }
    }

    pub fn get(&self, word: &str) -> Option<Cow<'_, [Posting]>> {
        match self {
            Words::Built { words, .. } => words.get(word).map(|hits| Cow::Borrowed(hits.as_slice())),
            Words::Prepared { words, .. } => words.find(word).map(|at| Cow::Borrowed(words.postings(at))),
            Words::Many(parts) => {
                let mut found = parts.iter().filter_map(|(base, part)| part.get(word).map(|hits| (*base, hits))).peekable();
                found.peek().is_some().then(|| together(found))
            }
        }
    }

    pub fn has(&self, word: &str) -> bool {
        match self {
            Words::Many(parts) => parts.iter().any(|(_, part)| part.has(word)),
            _ => self.get(word).is_some(),
        }
    }

    /// The words from `start` on, in order, with the things that have them.
    pub fn from<'a>(&'a self, start: &str) -> Found<'a> {
        match self {
            Words::Built { words, .. } => Box::new(
                words.range(start.to_owned()..).map(|(word, hits)| (word.as_str(), Cow::Borrowed(hits.as_slice()))),
            ),
            Words::Prepared { words, .. } => {
                Box::new((words.from(start)..words.len()).map(|at| (words.text(at), Cow::Borrowed(words.postings(at)))))
            }
            Words::Many(parts) => {
                let mut ahead: Vec<_> = parts.iter().map(|(base, part)| (*base, part.from(start).peekable())).collect();
                Box::new(std::iter::from_fn(move || {
                    let word: &'a str = ahead.iter_mut().filter_map(|(_, part)| part.peek().map(|(word, _)| *word)).min()?;
                    let here = ahead.iter_mut().filter_map(|(base, part)| {
                        part.next_if(|(other, _)| *other == word).map(|(_, hits)| (*base, hits))
                    });
                    Some((word, together(here)))
                }))
            }
        }
    }

    /// The words that become `signature` when one letter is left out, at most `most`.
    pub fn spelled(&self, signature: &str, most: usize) -> Vec<&str> {
        match self {
            Words::Built { spellings, .. } => {
                spellings.get(signature).into_iter().flatten().take(most).map(String::as_str).collect()
            }
            Words::Prepared { words, spellings, .. } => spellings
                .find(signature)
                .map_or(&[][..], |at| spellings.values(at))
                .iter()
                .take(most)
                .map(|&word| words.text(word as usize))
                .collect(),
            Words::Many(parts) => {
                let found: BTreeSet<_> = parts.iter().flat_map(|(_, part)| part.spelled(signature, most)).collect();
                found.into_iter().take(most).collect()
            }
        }
    }

    pub fn has_spelled(&self, signature: &str) -> bool {
        match self {
            Words::Built { spellings, .. } => spellings.contains_key(signature),
            Words::Prepared { spellings, .. } => spellings.find(signature).is_some(),
            Words::Many(parts) => parts.iter().any(|(_, part)| part.has_spelled(signature)),
        }
    }
}

/// The things of the list, in its order.
#[allow(clippy::large_enum_variant)] // a handful live at once; a box would cost a jump on every lookup
pub(crate) enum Records {
    Built { records: Vec<Record>, ids: HashMap<String, usize> },
    /// `lines`: the line of each record as written in the list. `about`: two numbers each, its kind and whether it is
    /// bare, then the place of its ID among all IDs in order. `ids`: the IDs in order, each with the place of its record. A record is read when it is first asked for.
    Prepared { lines: Table, about: Part<u32>, kinds: Vec<String>, ids: Table, read: Vec<OnceLock<Box<Record>>> },
    /// Several parts as one, each with the place of its first thing.
    Many(Vec<(usize, Records)>),
}

fn part(parts: &[(usize, Records)], at: usize) -> (&Records, usize) {
    let (base, records) = &parts[parts.partition_point(|(base, _)| *base <= at) - 1];
    (records, at - base)
}

impl Records {
    pub fn len(&self) -> usize {
        match self {
            Records::Built { records, .. } => records.len(),
            Records::Prepared { read, .. } => read.len(),
            Records::Many(parts) => parts.iter().map(|(_, part)| part.len()).sum(),
        }
    }

    pub fn record(&self, at: usize) -> &Record {
        match self {
            Records::Built { records, .. } => &records[at],
            Records::Prepared { lines, read, .. } => read[at].get_or_init(|| Box::new(crate::record(lines.text(at)))),
            Records::Many(parts) => {
                let (records, at) = part(parts, at);
                records.record(at)
            }
        }
    }

    pub fn position(&self, id: &str) -> Option<usize> {
        match self {
            Records::Built { ids, .. } => ids.get(id).copied(),
            Records::Prepared { ids, read, .. } => {
                let at = ids.values(ids.find(id)?).first().copied()? as usize;
                (at < read.len()).then_some(at)
            }
            Records::Many(parts) => parts.iter().find_map(|(base, part)| part.position(id).map(|at| at + base)),
        }
    }

    pub fn kind(&self, at: usize) -> &str {
        match self {
            Records::Built { records, .. } => &records[at].kind,
            Records::Prepared { about, kinds, .. } => {
                let kind = about.slice().get(at * 2).map_or(0, |&packed| (packed >> 1) as usize);
                kinds.get(kind).map_or("", String::as_str)
            }
            Records::Many(parts) => {
                let (records, at) = part(parts, at);
                records.kind(at)
            }
        }
    }

    /// A command with nothing but its sentence: nobody described it in plain words in other languages.
    pub fn bare(&self, at: usize) -> bool {
        match self {
            Records::Built { records, .. } => crate::bare(&records[at]),
            Records::Prepared { about, .. } => about.slice().get(at * 2).is_some_and(|&p| p & 1 == 1),
            Records::Many(parts) => {
                let (records, at) = part(parts, at);
                records.bare(at)
            }
        }
    }

    /// Which of two comes first by ID. A prepared index has the places already worked out.
    pub fn by_id(&self, a: usize, b: usize) -> std::cmp::Ordering {
        match self {
            Records::Built { records, .. } => records[a].id.cmp(&records[b].id),
            Records::Prepared { about, .. } => about.slice().get(a * 2 + 1).cmp(&about.slice().get(b * 2 + 1)),
            Records::Many(_) => self.id(a).cmp(self.id(b)),
        }
    }

    pub fn id(&self, at: usize) -> &[u8] {
        match self {
            Records::Built { records, .. } => records[at].id.as_bytes(),
            Records::Prepared { lines, .. } => lines.key(at).split(|&byte| byte == b'\t').next().unwrap_or_default(),
            Records::Many(parts) => {
                let (records, at) = part(parts, at);
                records.id(at)
            }
        }
    }
}
