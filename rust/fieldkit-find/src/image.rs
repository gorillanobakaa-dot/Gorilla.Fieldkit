//! A prepared index: the list read once and written as sorted tables, so that opening it again reads no list at all.
//! The file is checked whole before it is used; anything wrong with it means the text of the list is read instead.
//!
//! magic, stamp of the list (2 x u64), checksum of the rest (u64), then sections, each its length (u64) and its bytes
//! padded to 8. Numbers are in the order of the computer that wrote them: the file never leaves it.
use crate::store::{Bytes, Data, Part, Posting, Records, Table, Words};
use crate::Index;
use std::ops::Range;
use std::sync::OnceLock;

const MAGIC: &[u8; 8] = b"FKFIDX\x00\x02";
const HEAD: usize = 32;

/// What the list was when the index was made: its size and its time of change.
pub type Stamp = (u64, u64);

/// An index held in memory (a file that cannot be mapped, and the tests).
pub struct Owned(Vec<u64>, usize);

impl Owned {
    pub fn new(bytes: &[u8]) -> Self {
        let mut words = vec![0u64; bytes.len().div_ceil(8)];
        for (word, part) in words.iter_mut().zip(bytes.chunks(8)) {
            let mut whole = [0; 8];
            whole[..part.len()].copy_from_slice(part);
            *word = u64::from_ne_bytes(whole);
        }
        Owned(words, bytes.len())
    }
}

impl Bytes for Owned {
    fn bytes(&self) -> &[u8] {
        // SAFETY: the words hold at least `self.1` bytes, and bytes need no alignment.
        unsafe { std::slice::from_raw_parts(self.0.as_ptr().cast(), self.1) }
    }
}

/// Not a defence against somebody who writes the file on purpose: it finds a file that was cut or damaged.
fn checksum(bytes: &[u8]) -> u64 {
    let mut parts = bytes.chunks_exact(8);
    let mut sum = 0xcbf2_9ce4_8422_2325u64;
    for part in &mut parts {
        let word = u64::from_ne_bytes(part.try_into().expect("8 bytes"));
        sum = (sum ^ word).wrapping_mul(0x100_0000_01b3).rotate_left(29);
    }
    for &byte in parts.remainder() {
        sum = (sum ^ u64::from(byte)).wrapping_mul(0x100_0000_01b3);
    }
    sum
}

fn section(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(&(bytes.len() as u64).to_ne_bytes());
    out.extend_from_slice(bytes);
    out.resize(out.len().next_multiple_of(8), 0);
}

fn packed(numbers: &[u32]) -> Vec<u8> {
    numbers.iter().flat_map(|n| n.to_ne_bytes()).collect()
}

/// Four sections: where each key ends, the keys, where each run of numbers ends, the numbers. Keys come in order.
fn table<'a>(out: &mut Vec<u8>, rows: impl Iterator<Item = (&'a [u8], Vec<u32>)>) -> Result<(), String> {
    let (mut key_ends, mut keys, mut value_ends, mut values) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for (key, run) in rows {
        keys.extend_from_slice(key);
        values.extend(run);
        key_ends.push(u32::try_from(keys.len()).map_err(|_| "The search list is too large to prepare.")?);
        value_ends.push(u32::try_from(values.len()).map_err(|_| "The search list is too large to prepare.")?);
    }
    section(out, &packed(&key_ends));
    section(out, &keys);
    section(out, &packed(&value_ends));
    section(out, &packed(&values));
    Ok(())
}

/// Write the prepared index of a list.
pub fn prepare(text: &str, stamp: Stamp) -> Result<Vec<u8>, String> {
    let index = Index::open(text)?;
    let Records::Built { records, ids } = &index.records else { unreachable!("read from text") };
    let mut lines = Vec::with_capacity(records.len());
    let mut shelves = String::new();
    for line in text.lines().skip(1) {
        match line.split('\t').nth(1) {
            Some("lang" | "topic") => {
                shelves.push_str(line);
                shelves.push('\n');
            }
            _ => lines.push(line),
        }
    }
    let mut kinds: Vec<&str> = records.iter().map(|r| r.kind.as_str()).collect();
    kinds.sort_unstable();
    kinds.dedup();
    let mut ordered: Vec<_> = ids.iter().collect();
    ordered.sort_unstable();
    let mut about = vec![0u32; records.len() * 2];
    for (place, &(_, &at)) in ordered.iter().enumerate() {
        let record = &records[at];
        let kind = kinds.binary_search(&record.kind.as_str()).expect("listed") as u32;
        about[at * 2] = kind << 1 | u32::from(crate::bare(record));
        about[at * 2 + 1] = place as u32;
    }

    let mut body = Vec::new();
    section(&mut body, shelves.as_bytes());
    section(&mut body, kinds.join("\n").as_bytes());
    table(&mut body, lines.iter().map(|line| (line.as_bytes(), Vec::new())))?;
    section(&mut body, &packed(&about));
    table(&mut body, ordered.into_iter().map(|(id, &at)| (id.as_bytes(), vec![at as u32])))?;
    for layer in &index.layers {
        let Words::Built { exact, words, spellings } = &layer.words else { unreachable!("read from text") };
        let mut exact: Vec<_> = exact.iter().collect();
        exact.sort_unstable_by_key(|(phrase, _)| *phrase);
        table(&mut body, exact.into_iter().map(|(phrase, ids)| (phrase.as_bytes(), ids.clone())))?;
        let flat = |hits: &[Posting]| hits.iter().flat_map(|hit| [hit.id, hit.weight]).collect();
        table(&mut body, words.iter().map(|(word, hits)| (word.as_bytes(), flat(hits))))?;
        let places: std::collections::HashMap<&str, u32> =
            words.keys().enumerate().map(|(at, word)| (word.as_str(), at as u32)).collect();
        let mut spellings: Vec<_> = spellings.iter().collect();
        spellings.sort_unstable_by_key(|(signature, _)| *signature);
        table(
            &mut body,
            spellings.into_iter().map(|(signature, found)| {
                (signature.as_bytes(), found.iter().map(|word| places[word.as_str()]).collect())
            }),
        )?;
    }

    let mut out = Vec::with_capacity(HEAD + body.len());
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&stamp.0.to_ne_bytes());
    out.extend_from_slice(&stamp.1.to_ne_bytes());
    out.extend_from_slice(&checksum(&body).to_ne_bytes());
    out.extend_from_slice(&body);
    Ok(out)
}

struct Reader {
    data: Data,
    at: usize,
}

impl Reader {
    fn section(&mut self) -> Result<Range<usize>, String> {
        let bytes = self.data.bytes();
        let start = self.at + 8;
        let length = bytes
            .get(self.at..start)
            .map(|part| u64::from_ne_bytes(part.try_into().expect("8 bytes")))
            .and_then(|length| usize::try_from(length).ok())
            .filter(|&length| length <= bytes.len().saturating_sub(start))
            .ok_or("The prepared index is cut short.")?;
        self.at = (start + length).next_multiple_of(8);
        Ok(start..start + length)
    }

    fn numbers(&mut self) -> Result<Part<u32>, String> {
        let at = self.section()?;
        Ok(Part::numbers(&self.data, at))
    }

    fn table(&mut self) -> Result<Table, String> {
        Ok(Table {
            key_ends: self.numbers()?,
            keys: Part::bytes(&self.data.clone(), self.section()?),
            value_ends: self.numbers()?,
            values: self.numbers()?,
        })
    }

    fn text(&mut self) -> Result<String, String> {
        let at = self.section()?;
        let text = std::str::from_utf8(&self.data.bytes()[at]).map_err(|_| "The prepared index is damaged.")?;
        Ok(text.to_owned())
    }
}

impl Index {
    /// Open a prepared index of the list that has this stamp. An error says why it cannot be used.
    pub fn open_prepared(data: Data, stamp: Stamp) -> Result<Self, String> {
        let bytes = data.bytes();
        if bytes.len() < HEAD || &bytes[..8] != MAGIC {
            return Err("The prepared index uses a different format.".into());
        }
        let number = |at: usize| u64::from_ne_bytes(bytes[at..at + 8].try_into().expect("8 bytes"));
        if (number(8), number(16)) != stamp {
            return Err("The prepared index is of another version of the list.".into());
        }
        if number(24) != checksum(&bytes[HEAD..]) {
            return Err("The prepared index is damaged.".into());
        }
        let mut read = Reader { data: data.clone(), at: HEAD };
        let mut index = Index::empty();
        for line in read.text()?.lines() {
            index.shelf(line);
        }
        let kinds = read.text()?.lines().map(str::to_owned).collect();
        let lines = read.table()?;
        let about = read.numbers()?;
        let ids = read.table()?;
        let things = lines.len();
        if things == 0 || about.slice().len() != things * 2 {
            return Err("The prepared index is damaged.".into());
        }
        let cells = std::iter::repeat_with(OnceLock::new).take(things).collect();
        index.records = Records::Prepared { lines, about, kinds, ids, read: cells };
        for layer in &mut index.layers {
            layer.words = Words::Prepared { exact: read.table()?, words: read.table()?, spellings: read.table()? };
        }
        Ok(index)
    }
}
