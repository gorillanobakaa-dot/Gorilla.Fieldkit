//! Read-only discovery over a validated local capability snapshot.
use std::borrow::Cow;
use std::cmp::Reverse;
use std::collections::{BTreeSet, HashMap};
use std::fmt::Write;

#[cfg(not(target_arch = "wasm32"))]
mod files;
mod image;
mod store;
mod words;
#[cfg(target_arch = "wasm32")]
mod wasm;

#[cfg(not(target_arch = "wasm32"))]
pub use files::{open_file, open_files, prepare_file};
pub use image::{prepare, Owned, Stamp};
pub use store::Bytes;
use store::{Posting, Records, Words};

const HEADER: &str = "FIELDKIT-FIND\t2";
/// The largest list that is read: above it the memory of the index is more than a person's computer should give.
/// A 32-bit program (the module Gorilla OpenCode carries) has less to give.
#[cfg(target_pointer_width = "64")]
pub const MAX_SNAPSHOT: usize = 1024 * 1024 * 1024;
#[cfg(not(target_pointer_width = "64"))]
pub const MAX_SNAPSHOT: usize = 32 * 1024 * 1024;
const MAX_QUERY: usize = 1024;
const LIMIT: usize = 3;
/// A word in the names of at most this many things says which one is meant.
const RARE: usize = 24;
/// The longest message `offer` reads: a pasted log is not a request.
const MAX_MESSAGE: usize = 4096;
/// Words in the names of a few things that people say about anything: never the reason to offer one.
const NEVER_ENOUGH: &[&str] = &["all"];

#[derive(Debug)]
pub struct Record {
    pub id: String,
    pub kind: String,
    pub name: String,
    pub summary: String,
    pub aliases: Vec<String>,
    pub reference: String,
    /// What it is called in each language that has a name for it.
    pub labels: HashMap<String, String>,
}

pub struct Search<'a> {
    pub hits: Vec<&'a Record>,
    pub correction: Option<String>,
    /// When nothing was found: the word of the list nearest to one typed, and how alike they are (0 to 1).
    pub closest: Option<(String, f32)>,
}

impl<'a> Search<'a> {
    fn of(hits: Vec<&'a Record>, correction: Option<String>) -> Self {
        Search { hits, correction, closest: None }
    }
}

/// A shelf of the browse menu: a plain label and the IDs on it.
pub struct Topic {
    pub label: String,
    pub labels: HashMap<String, String>,
    pub ids: Vec<String>,
    broad: BTreeSet<String>,
}

pub struct Index {
    records: Records,
    topics: Vec<Topic>,
    languages: Vec<Language>,
    /// English, then one per language.
    layers: Vec<Layer>,
    /// The layer of the screens' language.
    language: usize,
}

fn tokens(value: &str) -> impl Iterator<Item = String> + '_ {
    value
        .split(|ch: char| !ch.is_alphanumeric())
        .filter(|part| !part.is_empty())
        .map(|part| part.to_lowercase().replace('ß', "ss").chars().map(plain).collect())
}

/// The order of a list as a reader sees it: no case, no diacritics.
pub fn sort_key(line: &str) -> String {
    line.to_lowercase().chars().map(plain).collect()
}

/// "fișier" and "fisier" are the same word: people type without the marks.
fn plain(ch: char) -> char {
    match ch {
        'ă' | 'â' | 'á' | 'à' | 'ä' | 'ã' => 'a',
        'é' | 'è' | 'ê' | 'ë' => 'e',
        'î' | 'í' | 'ì' | 'ï' => 'i',
        'ó' | 'ò' | 'ô' | 'ö' | 'õ' => 'o',
        'ú' | 'ù' | 'û' | 'ü' => 'u',
        'ș' | 'ş' => 's',
        'ț' | 'ţ' => 't',
        'ç' => 'c',
        'ñ' => 'n',
        'ё' => 'е',
        other => other,
    }
}

/// "fk plan progress" and "fieldkit plan progress" ask for what "plan progress" asks for: a command typed into the
/// menu is no new kind of search (E10 test 2, owner 2026-12-11: it found a different tool).
fn typed_command(query: &str) -> &str {
    let trimmed = query.trim_start();
    match trimmed.split_once(char::is_whitespace) {
        Some((first, rest)) if matches!(first.to_lowercase().as_str(), "fk" | "fieldkit") && !rest.trim().is_empty() => {
            rest.trim_start()
        }
        _ => query,
    }
}

fn key(value: &str) -> String {
    tokens(value).collect::<Vec<_>>().join(" ")
}

/// Whether a word says nothing about the job (words.yaml `little`, English and Romanian).
fn little(word: &str) -> bool {
    words::data().little.contains(word)
}

fn deletes(word: &[char]) -> impl Iterator<Item = String> + '_ {
    (0..word.len()).map(|drop_at| word[..drop_at].iter().chain(&word[drop_at + 1..]).collect())
}

fn one_edit(a: &[char], b: &[char]) -> bool {
    let common = a.iter().zip(b).take_while(|(a, b)| a == b).count();
    let (a, b) = (&a[common..], &b[common..]);
    match (a.len().cmp(&b.len()), a, b) {
        (std::cmp::Ordering::Less, _, [_, rest @ ..]) => a == rest,
        (std::cmp::Ordering::Greater, [_, rest @ ..], _) => b == rest,
        (_, [_, a_tail @ ..], [_, b_tail @ ..]) if a_tail == b_tail => true,
        (_, [a0, a1, a_tail @ ..], [b0, b1, b_tail @ ..]) => {
            a0 == b1 && a1 == b0 && a_tail == b_tail
        }
        _ => false,
    }
}

/// The words of one language. Layer 0 is English and what is in the list without a language.
#[derive(Default)]
struct Layer {
    words: Words,
    little: BTreeSet<String>,
}

impl Layer {
    fn add(&mut self, id: usize, names: &[&str], summary: &str) {
        let Words::Built { exact, words, .. } = &mut self.words else { return };
        let id = id as u32;
        let mut weights = HashMap::new();
        for name in names {
            let phrase = key(name);
            if !phrase.is_empty() {
                let ids = exact.entry(phrase).or_default();
                if ids.last() != Some(&id) {
                    ids.push(id);
                }
            }
            for word in tokens(name) {
                weights.insert(word, 8);
            }
        }
        for word in tokens(summary) {
            weights.entry(word).or_insert(2);
        }
        for (word, weight) in weights {
            words.entry(word).or_default().push(Posting { id, weight });
        }
    }

    /// Whether this layer can change the answer. A language that has none of the words, as they are or misspelt, says
    /// the same as English, and most searches touch one or two languages.
    fn touches(&self, query: &str) -> bool {
        let words = &self.words;
        !words.exact(&key(query)).is_empty()
            || tokens(query).any(|word| {
                let chars: Vec<_> = word.chars().collect();
                let longer = words.from(&word).next();
                self.little.contains(&word)
                    || longer.is_some_and(|(other, _)| other.starts_with(&word))
                    || words.has_spelled(&word)
                    || deletes(&chars).any(|part| words.has_spelled(&part) || words.has(&part))
                    || (2..=3).any(|cut| {
                        chars.len() > cut && words.has(&chars[..chars.len() - cut].iter().collect::<String>())
                    })
            })
    }

    fn finish(&mut self) {
        let Words::Built { words, spellings, .. } = &mut self.words else { return };
        for (word, hits) in words.iter() {
            let chars: Vec<_> = word.chars().collect();
            if (2..=33).contains(&chars.len()) && hits.iter().any(|hit| hit.weight == 8) {
                for signature in deletes(&chars).collect::<BTreeSet<_>>() {
                    spellings.entry(signature).or_default().push(word.clone());
                }
            }
        }
    }
}

/// A language of the list: its code, its own name, and the words of the screens in it.
pub struct Language {
    pub code: String,
    pub name: String,
    say: HashMap<String, String>,
}

/// The screens in English: what a language does not say is said in English.
const ENGLISH: &[(&str, &str)] = &[
    ("title", "Find with Fieldkit"),
    ("ask", "What do you want to do?"),
    ("example", "You can write something like: my computer gets too hot"),
    ("see", "See things I can do"),
    ("about", "What is it about?"),
    ("more", "More"),
    ("back", "Back"),
    ("leave", "Leave"),
    ("pick", "Type {n} for: {row}"),
    ("alltools", "See every tool, A to Z"),
    ("allhead", "Every tool, A to Z:"),
    ("prompt", "Type a number, or write what you want, then press Enter:"),
    ("undo", "Undo something I just did"),
    ("heading", "For “{typed}”:"),
    ("corrected", "For “{typed}” I looked for “{found}”:"),
    ("nothing", "I found nothing close to “{typed}”. Try other words, or press Enter to look around."),
    ("only", "Type one of these: {numbers}."),
    ("wrong", "That number is not on the screen."),
    ("start", "Do it now"),
    ("show", "Show it now"),
    ("read", "Read how to use it"),
    ("closed", "The explanation did not open here. Type:"),
    ("language", "Language"),
    ("maybe", "For “{typed}”, did you mean “{found}”?"),
    ("none", "I couldn't find a close match. Try other words, or run: fieldkit find"),
    ("closest", "Closest: “{found}” (similarity {score} of 1)."),
    // Not a screen: phrases that ask how Find is used (`asks_how`), separated by ";".
    ("how", "how does it work;how does this work;how it works;how do i use it;how do i use this;how to use it;how to use this;how to use;what can you do;what can i do;help"),
];

/// The letters of a Russian keyboard on the keys of an English one, for words typed with the wrong one on.
const KEYS: (&str, &str) = ("qwertyuiop[]asdfghjkl;'zxcvbnm,.`", "йцукенгшщзхъфывапролджэячсмитьбюё");

fn other_keyboard(query: &str) -> Option<String> {
    let english = query.chars().all(|ch| ch == ' ' || KEYS.0.contains(ch.to_ascii_lowercase()));
    english.then(|| {
        let lower = query.chars().map(|ch| ch.to_ascii_lowercase());
        lower
            .map(|ch| KEYS.0.chars().position(|k| k == ch).and_then(|at| KEYS.1.chars().nth(at)).unwrap_or(ch))
            .collect()
    })
}

/// "ro=first phrase;second|es=...": the first phrase is the label in that language.
fn said(cell: Option<&&str>) -> HashMap<String, Vec<String>> {
    cell.into_iter()
        .flat_map(|cell| cell.split('|'))
        .filter_map(|part| part.split_once('='))
        .map(|(code, phrases)| (code.to_owned(), phrases.split(';').map(str::to_owned).collect()))
        .collect()
}

fn labels(said: &HashMap<String, Vec<String>>) -> HashMap<String, String> {
    said.iter().map(|(code, phrases)| (code.clone(), phrases[0].clone())).collect()
}

/// The thing on one line of the list. A line that is too short gives empty parts, never a panic.
fn record(line: &str) -> Record {
    let fields: Vec<_> = line.split('\t').collect();
    let at = |n: usize| fields.get(n).copied().unwrap_or_default();
    Record {
        id: at(0).into(),
        kind: at(1).into(),
        name: at(2).into(),
        summary: at(3).into(),
        aliases: at(4).split('|').filter(|s| !s.is_empty()).map(str::to_owned).collect(),
        reference: at(5).into(),
        labels: labels(&said(fields.get(6))),
    }
}

/// A command's sentence (`does.`) is read, never ranked: with it a command would tie with its tool.
fn bare(record: &Record) -> bool {
    record.labels.keys().all(|key| record.kind == "command" && key.starts_with("does."))
}

/// How good an answer is: the whole phrase, then how many of its words, then nothing had to be corrected.
type Fit = (bool, u16, bool);

impl Index {
    pub fn open(text: &str) -> Result<Self, String> {
        if text.len() > MAX_SNAPSHOT {
            return Err("The search list is too large.".into());
        }
        let mut lines = text.lines();
        if !matches!(lines.next(), Some("FIELDKIT-FIND\t1" | HEADER)) {
            return Err("This search list uses a different format.".into());
        }
        let mut index = Self::empty();
        let (mut records, mut ids) = (Vec::<Record>::new(), HashMap::new());
        let mut seen = BTreeSet::new();
        let mut waiting = Vec::new();
        for (offset, line) in lines.enumerate() {
            let fields: Vec<_> = line.split('\t').collect();
            let valid = (6..=7).contains(&fields.len())
                && fields[0]
                    .split_once(':')
                    .is_some_and(|(kind, name)| kind == fields[1] && !name.is_empty())
                && !fields[2].is_empty()
                && !line.chars().any(|ch| ch != '\t' && ch.is_control());
            if !valid {
                return Err(format!("Invalid search record on line {}.", offset + 2));
            }
            if !seen.insert(fields[0]) {
                return Err(format!("Duplicate search record on line {}.", offset + 2));
            }
            match fields[1] {
                "lang" | "topic" => index.shelf(line),
                _ => {
                    let record = record(line);
                    let names: Vec<_> = std::iter::once(record.name.as_str())
                        .chain(record.aliases.iter().map(String::as_str))
                        .collect();
                    index.layers[0].add(records.len(), &names, &record.summary);
                    ids.insert(record.id.clone(), records.len());
                    waiting.push((records.len(), said(fields.get(6))));
                    records.push(record);
                }
            }
        }
        if records.is_empty() {
            return Err("The search list is empty.".into());
        }
        // After every line is read: a language may come after the records that use it.
        for (id, said) in waiting {
            for (at, language) in index.languages.iter().enumerate() {
                if let Some(phrases) = said.get(&language.code) {
                    let names: Vec<_> = phrases.iter().map(String::as_str).collect();
                    index.layers[at + 1].add(id, &names, "");
                }
            }
        }
        index.layers.iter_mut().for_each(Layer::finish);
        index.records = Records::Built { records, ids };
        Ok(index)
    }

    fn empty() -> Self {
        Self {
            records: Records::Built { records: Vec::new(), ids: HashMap::new() },
            topics: Vec::new(),
            languages: Vec::new(),
            layers: vec![Layer { little: tokens(&words::data().little_english).collect(), ..Layer::default() }],
            language: 0,
        }
    }

    /// A line that is not a thing: a language, or a shelf of the browse menu.
    fn shelf(&mut self, line: &str) {
        let fields: Vec<_> = line.split('\t').collect();
        if fields[1] == "lang" {
            self.languages.push(Language {
                code: fields[0]["lang:".len()..].into(),
                name: fields[2].into(),
                say: fields[4]
                    .split('|')
                    .filter_map(|part| part.split_once('='))
                    .map(|(k, v)| (k.to_owned(), v.to_owned()))
                    .collect(),
            });
            self.layers.push(Layer { little: tokens(fields[3]).collect(), ..Layer::default() });
        } else {
            self.topics.push(Topic {
                label: fields[2].into(),
                labels: labels(&said(fields.get(6))),
                broad: tokens(fields[4]).collect(),
                ids: fields[5].split('|').map(str::to_owned).collect(),
            });
        }
    }

    /// Several lists as one: a part of a list, or what only some callers may see. What is not given here is not
    /// opened, so it takes no part in ranking, correction or completion. The screens and the shelves are the first
    /// list's. A list that repeats a thing of an earlier one is refused whole, and named by its place.
    pub fn join(parts: Vec<Index>) -> (Option<Index>, Vec<usize>) {
        let mut kept: Vec<Index> = Vec::new();
        let mut refused = Vec::new();
        for (place, part) in parts.into_iter().enumerate() {
            let repeats = (0..part.records.len()).any(|at| {
                let id = std::str::from_utf8(part.records.id(at)).unwrap_or_default();
                kept.iter().any(|earlier| earlier.records.position(id).is_some())
            });
            if repeats {
                refused.push(place);
            } else {
                kept.push(part);
            }
        }
        if kept.len() < 2 {
            return (kept.pop(), refused);
        }
        let mut kept = kept.into_iter();
        let mut first = kept.next().expect("two or more");
        let mut records = Vec::new();
        let mut words: Vec<Vec<(u32, Words)>> = Vec::new();
        for layer in &mut first.layers {
            words.push(vec![(0, std::mem::take(&mut layer.words))]);
        }
        let mut base = first.records.len();
        records.push((0, std::mem::replace(&mut first.records, Records::Many(Vec::new()))));
        for mut part in kept {
            let codes: Vec<_> = part.languages.iter().map(|l| l.code.clone()).collect();
            for (at, layer) in part.layers.iter_mut().enumerate() {
                // English is the first of both; another language is matched by its code.
                let place = match at.checked_sub(1) {
                    None => Some(0),
                    Some(at) => first.languages.iter().position(|l| l.code == codes[at]).map(|found| found + 1),
                };
                if let Some(place) = place {
                    words[place].push((base as u32, std::mem::take(&mut layer.words)));
                }
            }
            let things = part.records.len();
            records.push((base, part.records));
            base += things;
        }
        for (layer, parts) in first.layers.iter_mut().zip(words) {
            layer.words = Words::Many(parts);
        }
        first.records = Records::Many(records);
        (Some(first), refused)
    }

    /// Every record of one kind, A to Z by its name: the one plain list (E10 test 2, finding 16).
    pub fn all_of(&self, kind: &str) -> Vec<&Record> {
        let mut found: Vec<&Record> =
            (0..self.records.len()).filter(|&at| self.records.kind(at) == kind).map(|at| self.records.record(at)).collect();
        found.sort_by_key(|r| r.name.to_lowercase());
        found
    }

    pub fn get(&self, id: &str) -> Option<&Record> {
        self.records.position(id).map(|at| self.records.record(at))
    }

    pub fn topics(&self) -> &[Topic] {
        &self.topics
    }

    /// The shelf of one broad word ("LLM", "laptop"): what to do with it is the next question, not a guess.
    pub fn broad(&self, query: &str) -> Option<usize> {
        let words: Vec<_> = tokens(query).collect();
        self.topics.iter().position(|topic| words.len() == 1 && topic.broad.contains(&words[0]))
    }

    /// "how does it work", "cum se foloseste": the person asks how Find itself is used, not for a tool. The answer is
    /// what it can do, by topic, the same as Enter (owner, qwen.4 trial 2026-12-09: these found nothing or a wrong
    /// tool). One of the phrases of `how` (English and the language on), and every other word a little one.
    pub fn asks_how(&self, query: &str) -> bool {
        let words: Vec<_> = tokens(query).collect();
        let little = |word: &String| {
            little(word)
                || self.layers[0].little.contains(word)
                || self.layers[self.language].little.contains(word)
        };
        let english = ENGLISH.iter().find(|(k, _)| *k == "how").map_or("", |(_, v)| v);
        [english, self.say("how")].iter().flat_map(|said| said.split(';')).any(|phrase| {
            let asked: Vec<_> = tokens(phrase).collect();
            !asked.is_empty()
                && (0..words.len().saturating_sub(asked.len() - 1)).any(|at| {
                    words[at..at + asked.len()] == asked[..]
                        && words[..at].iter().chain(&words[at + asked.len()..]).all(little)
                })
        })
    }

    pub fn on_shelf(&self, topic: &Topic) -> Vec<&Record> {
        topic.ids.iter().filter_map(|id| self.get(id)).collect()
    }

    pub fn languages(&self) -> &[Language] {
        &self.languages
    }

    /// The language of the screens: a code ("pt", "pt-BR"), or English for one that is not here.
    pub fn speak(&mut self, code: &str) {
        let short = code.split(['-', '_', '.']).next().unwrap_or_default().to_lowercase();
        self.language = self.languages.iter().position(|l| l.code == short).map_or(0, |at| at + 1);
    }

    /// The code of a language named in its own words, as typed: "francais", "English".
    pub fn named_language(&self, typed: &str) -> Option<&str> {
        let typed = key(typed);
        let english = (typed == "english" && !self.languages.is_empty()).then_some("en");
        english.or_else(|| self.languages.iter().find(|l| key(&l.name) == typed).map(|l| l.code.as_str()))
    }

    pub fn speaks(&self) -> (&str, &str) {
        match self.language {
            0 => ("en", "English"),
            at => (&self.languages[at - 1].code, &self.languages[at - 1].name),
        }
    }

    /// The words of a screen in the chosen language.
    pub fn say(&self, what: &str) -> &str {
        let chosen = self.language.checked_sub(1).and_then(|at| self.languages[at].say.get(what));
        chosen.map(String::as_str).unwrap_or_else(|| ENGLISH.iter().find(|(k, _)| *k == what).map_or("", |(_, v)| v))
    }

    /// What starts with the last word typed, in the chosen language first: at most three words.
    pub fn complete(&self, prefix: &str) -> Vec<&str> {
        let prefix = key(prefix);
        if prefix.is_empty() || prefix.len() > MAX_QUERY {
            return Vec::new();
        }
        let mut found: Vec<&str> = Vec::new();
        for layer in [self.language, 0] {
            let words = self.layers[layer].words.from(&prefix);
            let mut words: Vec<_> = words
                .take_while(|(word, _)| word.starts_with(&prefix))
                .map(|(word, hits)| (hits.iter().filter(|hit| hit.weight == 8).count(), word))
                .filter(|(named, word)| *named > 0 && word.chars().count() > 2)
                .collect();
            // The words most things are called by first.
            words.sort_by_key(|&(named, word)| (Reverse(named), word));
            for (_, word) in words {
                if found.len() < LIMIT && !found.contains(&word) {
                    found.push(word);
                }
            }
        }
        found
    }

    fn view(&self, layer: usize) -> View<'_> {
        View {
            records: &self.records,
            own: &self.layers[layer],
            base: (layer > 0).then(|| &self.layers[0]),
            every_word: false,
            code: layer.checked_sub(1).map(|at| self.languages[at].code.as_str()),
            screen: layer == self.language,
        }
    }

    /// The words may be in any language of the list, whatever the language of the screens. The language that knows most
    /// of them answers; between equals, the one of the screens, then English.
    pub fn search(&self, query: &str, kind: Option<&str>) -> Search<'_> {
        let query = typed_command(query);
        if query.len() > MAX_QUERY {
            return Search::of(Vec::new(), None);
        }
        if let Some(record) = self
            .get(query.trim())
            .filter(|r| kind.is_none_or(|k| k == r.kind))
        {
            return Search::of(vec![record], None);
        }
        let best = self.best(query, kind);
        if best.1.hits.is_empty() || (best.1.correction.is_some() && !best.0 .0) {
            if let Some(other) = other_keyboard(query) {
                let (fit, mut found) = self.best(&other, kind);
                if !found.hits.is_empty() && fit.1 >= best.0 .1 {
                    found.correction.get_or_insert(other);
                    return found;
                }
            }
        }
        let mut found = best.1;
        if found.hits.is_empty() {
            // Word stems (E10 test 2, finding 12): "raporteaza" shares its first letters with "raport", "riferisci"
            // with "riferire". A long word the list does not know is tried as the first word the list has that
            // starts like it.
            let stemmed: Vec<String> = tokens(query)
                .take(24)
                .map(|word| {
                    let stem: String = word.chars().take(5).collect();
                    if word.chars().count() < 6 || stem.len() < 5 {
                        return word;
                    }
                    self.complete(&stem).first().map_or(word, |near| (*near).to_owned())
                })
                .collect();
            let stemmed = stemmed.join(" ");
            if stemmed != key(query) {
                let (_, by_stem) = self.best(&stemmed, kind);
                if !by_stem.hits.is_empty() {
                    return by_stem;
                }
            }
            found.closest = self.closest(query);
        }
        found
    }

    /// For a search that found nothing: the word of the list nearest to a word typed that the list does not know, in
    /// the language of the screens or in English, with how alike they are (1 is the same word).
    pub fn closest(&self, query: &str) -> Option<(String, f32)> {
        if query.len() > MAX_QUERY {
            return None;
        }
        let mut views = vec![self.view(self.language)];
        if self.language != 0 {
            views.push(self.view(0));
        }
        let typed: Vec<String> = tokens(query).take(24).collect();
        views
            .iter()
            .flat_map(|view| {
                typed
                    .iter()
                    .filter(|word| view.meaningful(word) && !view.known(word))
                    .filter_map(|word| view.closest(word))
                    .collect::<Vec<_>>()
            })
            .max_by(|(x, a), (y, b)| a.total_cmp(b).then_with(|| y.cmp(x)))
    }

    fn best(&self, query: &str, kind: Option<&str>) -> (Fit, Search<'_>) {
        // One word that had to be corrected is not somebody's whole phrase: "Bild" is German, not a misspelt "build".
        // And a word that was corrected does not count more than one that was right as typed.
        let rank = |fit: Fit| (fit.0 && (fit.2 || fit.1 > 1), fit.1.saturating_sub(u16::from(!fit.2)), fit.2);
        let mut best = self.view(self.language).search(query, kind);
        let others = (0..self.layers.len()).filter(|layer| *layer != self.language);
        for layer in others.filter(|layer| *layer == 0 || self.layers[*layer].touches(query)) {
            let other = self.view(layer).search(query, kind);
            if !other.1.hits.is_empty() && (best.1.hits.is_empty() || rank(other.0) > rank(best.0)) {
                best = other;
            }
        }
        best
    }

    /// What fits a message somebody wrote to a model, who did not ask for a tool: each sentence is searched on its own,
    /// and a result counts only when a rare word of its name is in that sentence. Nothing is better than a guess here,
    /// so only the words of the list without a language count.
    pub fn offer(&self, message: &str) -> Vec<&Record> {
        let mut found: Vec<&Record> = Vec::new();
        if message.len() > MAX_MESSAGE {
            return found;
        }
        // Every word counts: "explain what this function does" is not a request for `explain`.
        let view = View { every_word: true, ..self.view(0) };
        let parts = message.split(['\n', '?', '!', ';']);
        for sentence in parts.flat_map(|part| part.split(". ")) {
            let (_, search) = view.search(sentence, None);
            let said: BTreeSet<_> = tokens(search.correction.as_deref().unwrap_or(sentence))
                .filter(|word| view.meaningful(word))
                .collect();
            for record in search.hits {
                let names = std::iter::once(&record.name).chain(&record.aliases);
                let named: BTreeSet<_> = names.flat_map(|name| tokens(name)).collect();
                let rare = said
                    .intersection(&named)
                    .any(|word| !NEVER_ENOUGH.contains(&word.as_str()) && view.named(word, None) <= RARE);
                if rare && found.len() < LIMIT && !found.iter().any(|r| r.id == record.id) {
                    found.push(record);
                }
            }
        }
        found
    }
}

/// One language over the words without a language, which every one of them shares ("firefox", "github").
struct View<'a> {
    records: &'a Records,
    own: &'a Layer,
    base: Option<&'a Layer>,
    every_word: bool,
    /// The language of `own`; None for English.
    code: Option<&'a str>,
    /// `own` is the language of the screens: only there is a name on the screen something the person reads.
    screen: bool,
}

impl<'a> View<'a> {
    fn layers(&self) -> impl Iterator<Item = &'a Layer> {
        std::iter::once(self.own).chain(self.base)
    }

    fn meaningful(&self, word: &str) -> bool {
        !little(word) && (self.every_word || !self.own.little.contains(word))
    }

    fn known(&self, word: &str) -> bool {
        self.layers().any(|layer| layer.words.has(word))
    }

    /// The things that have the word, each once, in the order of the list.
    fn postings(&self, word: &str) -> Cow<'a, [Posting]> {
        let mut lists = self.layers().filter_map(|layer| layer.words.get(word));
        match (lists.next(), lists.next()) {
            (None, _) => Cow::Borrowed(&[]),
            (Some(one), None) => one,
            (Some(one), Some(other)) => {
                let mut all = [one.as_ref(), other.as_ref()].concat();
                all.sort_unstable_by_key(|hit| (hit.id, Reverse(hit.weight)));
                all.dedup_by_key(|hit| hit.id);
                Cow::Owned(all)
            }
        }
    }

    /// How many things have the word in their name.
    fn named(&self, word: &str, kind: Option<&str>) -> usize {
        let hits = self.postings(word);
        hits.iter()
            .filter(|hit| hit.weight == 8 && kind.is_none_or(|k| k == self.records.kind(hit.id as usize)))
            .count()
    }

    /// The word the list knows for a word people say for a job ("laggy": slow), when the list does not know it itself.
    fn meant(&self, word: String) -> String {
        match words::data().intent.get(&word) {
            Some(other) if !self.known(&word) && self.known(other) => other.clone(),
            _ => word,
        }
    }

    fn search(&self, query: &str, kind: Option<&str>) -> (Fit, Search<'a>) {
        let typed: Vec<String> = tokens(query).map(|word| self.meant(word)).collect();
        let words: BTreeSet<_> = typed.iter().filter(|word| self.meaningful(word)).cloned().collect();
        let (fit, hits) = self.rank(query, &words, kind);
        let repairs: Vec<(String, Option<String>, bool)> = typed
            .into_iter()
            .enumerate()
            .map(|(position, word)| {
                let unknown = position < 24 && words.contains(&word) && !self.known(&word);
                // A real word is never corrected into another one: "shown in chat" is not "shown in what" (G8.4).
                let wrong = unknown && !words::data().known.contains(&word);
                let repair = wrong
                    .then(|| {
                        self.spelling(&word, kind)
                            .or_else(|| self.other_ending(&word))
                            .or_else(|| self.undoubled(&word, kind))
                    })
                    .flatten();
                (word, repair, unknown)
            })
            .collect();
        // Beside a word nothing is known about, a very short word is not changed either: "coc o prajitura" (bake a
        // cake) is no request about a "doc".
        let lost = repairs.iter().any(|(_, repair, unknown)| *unknown && repair.is_none());
        let corrected: Vec<_> = repairs
            .into_iter()
            .map(|(word, repair, _)| match repair {
                Some(repair) if !(lost && word.chars().count() < 4) => repair,
                _ => word,
            })
            .collect();
        let repaired_query = corrected.join(" ");
        // A word put for what was meant (`meant`) is no correction to show.
        let as_meant = tokens(query).map(|word| self.meant(word)).collect::<Vec<_>>().join(" ");
        let correction = (repaired_query != as_meant).then_some(repaired_query);
        if let Some(phrase) = &correction {
            let corrected_words = corrected
                .into_iter()
                .filter(|word| self.meaningful(word))
                .collect();
            let (fit, alternatives) = self.rank(phrase, &corrected_words, kind);
            if !alternatives.is_empty() {
                return ((fit.0, fit.1, false), Search::of(alternatives, correction));
            }
        }
        (fit, Search::of(hits, None))
    }

    fn rank(&self, query: &str, words: &BTreeSet<String>, kind: Option<&str>) -> (Fit, Vec<&'a Record>) {
        let mut scores = vec![(0u16, 0u16, 0u32); self.records.len()];
        let mut touched = Vec::new();
        let mut note = |id: usize, phrase: u16, word: u16, value: u32| {
            let score = &mut scores[id];
            if *score == (0, 0, 0) {
                touched.push(id);
            }
            *score = (score.0.max(phrase), score.1 + word, score.2 + value);
        };
        for word in words {
            let postings = self.postings(word);
            if !postings.is_empty() {
                let rarity = 512 / (1 + postings.len().ilog2());
                for hit in postings.iter() {
                    note(hit.id as usize, 0, 1, hit.weight * rarity as u32);
                }
            }
        }
        let phrase = key(query);
        for layer in self.layers() {
            for &id in layer.words.exact(&phrase).iter() {
                note(id as usize, 1, 0, 0);
            }
        }
        touched.retain(|id| kind.is_none_or(|k| k == self.records.kind(*id)));
        let best = touched.iter().map(|id| scores[*id]).max().unwrap_or_default();
        // One word out of three or more is a guess, and a wrong answer costs more than none.
        let guess = usize::from(best.1) * 2 < words.len();
        let fit = (best.0 > 0, best.1, true);
        // Somebody's whole phrase is the answer; a long text that happens to have the same words is not.
        let phrase_only = guess || (fit.0 && words.len() > 1);
        touched.retain(|id| scores[*id].0 > 0 || (!phrase_only && scores[*id].1 >= best.1));
        // Between equals, the one whose name on the screen has more of the words: "wo ist meine Datei" is the file
        // search ("Eine Datei ... finden"), not the duplicate finder ("Doppelte Dateien finden") that only shares a
        // word (qwen.4 trial, 2026-12-09: the list order decided). Counted only for the best, a handful.
        let top = touched.iter().map(|id| scores[*id]).max().unwrap_or_default();
        let named: HashMap<usize, usize> = touched
            .iter()
            .filter(|id| self.screen && scores[**id] == top)
            .map(|id| (*id, self.on_screen(*id, words)))
            .collect();
        let order = |a: &usize, b: &usize| {
            // Then what somebody described in plain words in other languages too, then the name.
            let shown = || named.get(b).unwrap_or(&0).cmp(named.get(a).unwrap_or(&0));
            let described = || self.records.bare(*a).cmp(&self.records.bare(*b));
            scores[*b].cmp(&scores[*a]).then_with(shown).then_with(described).then_with(|| self.records.by_id(*a, *b))
        };
        if touched.len() > LIMIT {
            touched.select_nth_unstable_by(LIMIT - 1, order);
            touched.truncate(LIMIT);
        }
        touched.sort_unstable_by(order);
        let records = touched.into_iter().map(|id| self.records.record(id)).collect();
        (fit, records)
    }

    /// How many of the words are in the record's name on the screen: its label in this language, else its name.
    fn on_screen(&self, id: usize, words: &BTreeSet<String>) -> usize {
        let record = self.records.record(id);
        let label = self.code.and_then(|code| record.labels.get(code)).unwrap_or(&record.name);
        tokens(label).filter(|word| words.contains(word)).count()
    }

    /// The same word with another ending ("discul": disc, "duplicates": duplicate), at most three letters apart.
    fn other_ending(&self, word: &str) -> Option<String> {
        let length = word.chars().count();
        if !(4..=32).contains(&length) {
            return None;
        }
        let shorter = (1..=3)
            .filter(|cut| length - cut >= 4)
            .map(|cut| word.chars().take(length - cut).collect());
        let longer = self.layers().flat_map(|layer| {
            layer
                .words
                .from(word)
                .map(|(other, _)| other)
                .take_while(|other| other.starts_with(word))
                .filter(|other| other.chars().count() <= length + 3)
                .map(str::to_owned)
        });
        shorter
            .chain(longer)
            .map(|other: String| (self.named(&other, None), other))
            .filter(|(count, _)| *count > 0)
            .max_by(|(a, x), (b, y)| a.cmp(b).then_with(|| y.cmp(x)))
            .map(|(_, other)| other)
    }

    /// A letter written twice by mistake and one more slip ("cladd": cald), as dyslexic typing often has.
    fn undoubled(&self, word: &str, kind: Option<&str>) -> Option<String> {
        let mut letters: Vec<char> = word.chars().collect();
        let before = letters.len();
        letters.dedup();
        if letters.len() == before || letters.len() < 4 {
            return None;
        }
        let single: String = letters.into_iter().collect();
        if self.named(&single, kind) > 0 {
            Some(single)
        } else {
            self.spelling(&single, kind)
        }
    }

    fn spelling(&self, word: &str, kind: Option<&str>) -> Option<String> {
        let input: Vec<_> = word.chars().collect();
        if !(3..=32).contains(&input.len()) {
            return None;
        }
        let signatures = std::iter::once(word.to_owned()).chain(deletes(&input));
        let mut candidates = BTreeSet::new();
        for signature in signatures {
            for layer in self.layers() {
                candidates.extend(layer.words.spelled(&signature, 32).into_iter().map(str::to_owned));
            }
            if self.known(&signature) {
                candidates.insert(signature);
            }
        }
        // Two words one edit away ("windos": window, windows): the one more things are called by. Never a little
        // word ("chat" is no "what"), and never one less alike than the floor ("doc" is no "dog").
        let data = words::data();
        candidates
            .into_iter()
            .filter(|candidate| self.meaningful(candidate))
            .filter(|candidate| {
                let other: Vec<_> = candidate.chars().collect();
                one_edit(&input, &other) && words::similarity(&input, &other, data.transposition) >= data.floor
            })
            .map(|candidate| (self.named(&candidate, kind), candidate))
            .filter(|(named, _)| *named > 0)
            .max_by(|(a, x), (b, y)| a.cmp(b).then_with(|| y.cmp(x)))
            .map(|(_, candidate)| candidate)
    }

    /// The word of the list nearest to `word`, up to two edits away, and how alike they are: said when nothing was
    /// found, so the person sees what was close and how close (G3.3).
    fn closest(&self, word: &str) -> Option<(String, f32)> {
        let input: Vec<_> = word.chars().collect();
        if !(3..=32).contains(&input.len()) {
            return None;
        }
        let mut signatures: BTreeSet<String> = deletes(&input).collect();
        let once: Vec<String> = signatures.iter().cloned().collect();
        for part in &once {
            signatures.extend(deletes(&part.chars().collect::<Vec<_>>()));
        }
        signatures.insert(word.to_owned());
        let mut candidates = BTreeSet::new();
        for signature in &signatures {
            for layer in self.layers() {
                candidates.extend(layer.words.spelled(signature, 32).into_iter().map(str::to_owned));
            }
            if self.known(signature) {
                candidates.insert(signature.clone());
            }
        }
        let transposition = words::data().transposition;
        candidates
            .into_iter()
            .filter(|candidate| candidate != word && self.meaningful(candidate) && self.named(candidate, None) > 0)
            .map(|candidate| (words::similarity(&input, &candidate.chars().collect::<Vec<_>>(), transposition), candidate))
            .max_by(|(a, x), (b, y)| a.total_cmp(b).then_with(|| y.cmp(x)))
            .map(|(score, candidate)| (candidate, score))
    }
}

fn json_string(out: &mut String, value: &str) {
    out.push('"');
    for ch in value.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            ch if ch.is_control() => {
                let _ = write!(out, "\\u{:04x}", ch as u32);
            }
            ch => out.push(ch),
        }
    }
    out.push('"');
}

impl Search<'_> {
    /// The model chooses a stable ID; callers use the same index to inspect it.
    pub fn compact_json(&self) -> String {
        let status = if self.hits.is_empty() {
            "no_match"
        } else if self.correction.is_some() {
            "suggestion"
        } else {
            "ok"
        };
        let mut results = String::new();
        for record in &self.hits {
            let mut row = String::from("{\"id\":");
            json_string(&mut row, &record.id);
            row.push_str(",\"label\":");
            let mut end = record.name.len().min(64);
            while !record.name.is_char_boundary(end) {
                end -= 1;
            }
            json_string(&mut row, &record.name[..end]);
            row.push('}');
            if results.len() + row.len() + 1 > 420 {
                break;
            }
            if !results.is_empty() {
                results.push(',');
            }
            results.push_str(&row);
        }
        let status = if !self.hits.is_empty() && results.is_empty() {
            "result_too_large"
        } else {
            status
        };
        let next = if status == "suggestion" {
            "confirm"
        } else if results.is_empty() {
            "browse"
        } else {
            "inspect"
        };
        let mut closest = String::new();
        if let (true, Some((word, score))) = (self.hits.is_empty(), &self.closest) {
            let mut end = word.len().min(64);
            while !word.is_char_boundary(end) {
                end -= 1;
            }
            closest.push_str(",\"closest\":{\"word\":");
            json_string(&mut closest, &word[..end]);
            let _ = write!(closest, ",\"score\":{score:.2}}}");
        }
        format!("{{\"v\":1,\"status\":\"{status}\",\"next\":\"{next}\",\"results\":[{results}]{closest}}}")
    }

    /// The answer to a message that asks how Find itself is used ("how does it work"): browse what it can do.
    pub fn how_json() -> &'static str {
        "{\"v\":1,\"status\":\"how\",\"next\":\"browse\",\"results\":[]}"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIST: &str = "FIELDKIT-FIND\t1
command:tools list\tcommand\ttools list\tevery tool\ttools list\tx
build-recipe:app-windows\tbuild-recipe\tBuild app-windows\tx\tapp-windows|windows app\tx
pipeline:app-windows\tpipeline\tPlan app-windows\tx\tapp-windows\tx
tool:bh-window\ttool\tbh-window\tx\tbh-window\tx
tool:fan-test\ttool\tfan-test\tTry the fan\tfan-test\tx
tool:lmstudio-log\ttool\tlmstudio-log\tWhat the model server did\tlmstudio-log|why is my local model slow\tx
tool:overhead\ttool\toverhead\tTime an LLM costs in a build\toverhead\tx
tool:models-menu\ttool\tmodels-menu\tEvery model\tchoose an llm|models-menu\tx
tool:thermal-monitor\ttool\tthermal-monitor\tTemperatures\tmy computer gets too hot|thermal-monitor\tx
";

    fn first(query: &str) -> String {
        let index = Index::open(LIST).unwrap();
        let found = index.search(query, None);
        found.hits.first().map_or(String::new(), |r| r.id.clone())
    }

    #[test]
    fn a_long_word_the_list_does_not_know_is_tried_by_its_stem() {
        // "thermalish" is nobody's word; its first letters are the start of "thermal".
        assert_eq!(first("thermalish"), "tool:thermal-monitor");
        assert_eq!(first("zzzzzzzzzz"), "");                  // nothing starts like it: still nothing
    }

    #[test]
    fn a_command_typed_with_fk_in_front_is_the_same_search() {
        assert_eq!(typed_command("fk plan progress"), "plan progress");
        assert_eq!(typed_command("  FieldKit   my computer gets too hot"), "my computer gets too hot");
        assert_eq!(typed_command("fk"), "fk");
        assert_eq!(typed_command("fkx plan"), "fkx plan");
        assert_eq!(first("fk my computer gets too hot"), "tool:thermal-monitor");
    }

    #[test]
    fn the_audited_queries_find_the_right_thing_first() {
        assert_eq!(first("tool lmstudio"), "tool:lmstudio-log");
        assert_eq!(first("LLM"), "tool:models-menu");
        assert_eq!(first("my computer gets too hot"), "tool:thermal-monitor");
        assert_eq!(first("why is my local model slow"), "tool:lmstudio-log");
    }

    #[test]
    fn a_misspelt_word_is_corrected_and_said() {
        let index = Index::open(LIST).unwrap();
        let found = index.search("fna", None);
        assert_eq!(found.correction.as_deref(), Some("fan"));
        assert_eq!(found.hits[0].id, "tool:fan-test");
        assert!(found.compact_json().contains("\"status\":\"suggestion\""));
        let two = index.search("windos", None);
        assert_eq!(two.correction.as_deref(), Some("windows"));
    }

    #[test]
    fn marks_endings_and_little_words_do_not_matter() {
        let list = format!("{LIST}tool:size\ttool\tsize\tFolders\tcurăț discul|ce ocupă loc pe disc\tx\n");
        let index = Index::open(&list).unwrap();
        for query in ["ce ocupa loc pe disc", "vreau sa curat discul", "discuri"] {
            let found = index.search(query, None);
            assert_eq!(found.hits.first().map(|r| r.id.as_str()), Some("tool:size"), "{query}");
        }
    }

    #[test]
    fn one_word_out_of_three_is_not_an_answer() {
        let index = Index::open(LIST).unwrap();
        assert!(index.search("bake bread computer", None).hits.is_empty());
    }

    #[test]
    fn a_message_is_offered_only_what_it_names() {
        let mut list = LIST.to_owned();
        for n in 0..=RARE {
            list += &format!("tool:write-{n}\ttool\twrite-{n}\tx\twrite\tx\n");
        }
        let index = Index::open(&list).unwrap();
        let ids = |message: &str| index.offer(message).iter().map(|r| r.id.clone()).collect::<Vec<_>>();
        // Each sentence on its own: as one question, the first hides the second.
        let long = "I had breakfast late and then went for a long walk outside. My computer gets too hot!";
        assert!(index.search(long, None).hits.is_empty());
        assert_eq!(ids(long), ["tool:thermal-monitor"]);
        // A word in many names, or only in a summary, points at nothing.
        assert!(!index.search("write", None).hits.is_empty() && ids("write").is_empty());
        assert!(!index.search("temperatures", None).hits.is_empty() && ids("temperatures").is_empty());
        let all = Index::open("FIELDKIT-FIND\t1\ncommand:check all\tcommand\tcheck all\t\t\tx\n").unwrap();
        assert!(!all.search("thanks, that is all", None).hits.is_empty() && all.offer("thanks, that is all").is_empty());
        assert!(ids(&"fan test\n".repeat(MAX_MESSAGE)).is_empty());
        assert_eq!(ids("fan test? fan test?"), ["tool:fan-test"]);
    }

    #[test]
    fn a_topic_is_a_shelf_and_never_a_result() {
        let list = format!("{LIST}topic:heat\ttopic\tMy zebra\t\t\ttool:fan-test|tool:gone\n");
        let index = Index::open(&list).unwrap();
        assert!(index.search("zebra", None).hits.is_empty());
        let shelf = index.on_shelf(&index.topics()[0]);
        assert_eq!(shelf.iter().map(|r| r.id.as_str()).collect::<Vec<_>>(), ["tool:fan-test"]);
    }

    const SPOKEN: &str = "FIELDKIT-FIND\t2
lang:de\tlang\tDeutsch\tmein ist das zu\task=Was?|back=Zurück\t\t
lang:ru\tlang\tРусский\tмой\task=Что?\t\t
tool:fan\ttool\tfan\tTry the fan\tfan|computer hot\tx\tde=Computer ist heiß;Lüfter laut|ru=компьютер греется
tool:ocr\ttool\tocr\tText in pictures\tread a picture\tx\tde=Bild lesen|ru=текст на картинке
build-recipe:firefox\tbuild-recipe\tBuild firefox\tx\tfirefox|build\tx\t
topic:0\ttopic\tMy computer\t\t\ttool:fan\tde=Mein Computer
";

    #[test]
    fn any_language_finds_whatever_the_screens_speak() {
        let mut index = Index::open(SPOKEN).unwrap();
        for screens in ["en", "de_DE.UTF-8", "ru", "xx"] {
            index.speak(screens);
            let first = |query: &str| index.search(query, None).hits.first().map_or(String::new(), |r| r.id.clone());
            for (query, want) in [
                ("mein Computer ist heiss", "tool:fan"),
                ("lufter", "tool:fan"),
                ("Bild", "tool:ocr"),
                ("компьютеры греются", "tool:fan"),
                ("rjvgm.nth", "tool:fan"),
                // A German word one letter from an English one does not take the place of the typing error.
                ("bild firfox", "build-recipe:firefox"),
            ] {
                assert_eq!(first(query), want, "{query} with screens in {screens}");
            }
            assert!(index.search("zzzzqqqq", None).hits.is_empty());
        }
    }

    #[test]
    fn what_was_described_in_plain_words_comes_before_a_bare_command() {
        let index = Index::open(
            "FIELDKIT-FIND\t2
lang:ca\tlang\tCatalà\t\t\t
command:a wifi\tcommand\twifi devices\tx\t\tx
tool:wifi\ttool\twifi\tx\tthe wifi is slow\tx\tca=no hi ha so",
        )
        .unwrap();
        let first = |query: &str| index.search(query, None).hits.first().map(|r| r.id.as_str());
        assert_eq!(first("my wifi is broken"), Some("tool:wifi"));
        // "so" is nothing in English and "sound" in Catalan.
        assert_eq!(first("so"), Some("tool:wifi"));
    }

    #[test]
    fn a_little_word_still_counts_in_a_message_that_asked_for_no_tool() {
        let index = Index::open("FIELDKIT-FIND\t2\ntool:explain\ttool\texplain\tx\t\tx").unwrap();
        assert!(index.offer("explain what this function does").is_empty());
        assert_eq!(index.offer("explain").len(), 1);
    }

    #[test]
    fn a_screen_without_words_in_a_language_is_in_english() {
        let mut index = Index::open(SPOKEN).unwrap();
        assert_eq!((index.speaks(), index.say("back")), (("en", "English"), "Back"));
        index.speak("de");
        assert_eq!((index.say("back"), index.say("leave")), ("Zurück", "Leave"));
        assert_eq!(index.topics()[0].labels["de"], "Mein Computer");
        assert_eq!((index.named_language("русский"), index.named_language("ENGLISH"), index.named_language("fan")), (Some("ru"), Some("en"), None));
        assert_eq!(index.complete("bi"), ["bild"]);
        assert_eq!(index.complete("fir"), ["firefox"]);
    }

    #[test]
    fn a_message_to_a_model_is_matched_without_the_other_languages() {
        let index = Index::open(SPOKEN).unwrap();
        assert!(index.offer("das Bild an der Wand").is_empty());
        assert_eq!(index.offer("my computer is hot").len(), 1);
    }

    #[test]
    fn nothing_close_says_so_and_the_answer_stays_small() {
        let index = Index::open(LIST).unwrap();
        let none = index.search("zzzzqqqq", None);
        assert!(none.hits.is_empty() && none.compact_json().contains("no_match"));
        for query in ["model", "tool", "computer", ""] {
            assert!(index.search(query, None).compact_json().len() < 512);
        }
    }

    fn prepared(list: &str, stamp: Stamp) -> Result<Index, String> {
        Index::open_prepared(std::sync::Arc::new(Owned::new(&prepare(list, (7, 7)).unwrap())), stamp)
    }

    /// Everything the screens and a model can ask, as text.
    fn answers(index: &mut Index) -> String {
        let mut out = String::new();
        let queries = [
            "tool:fan", "tool:fan-test", "LLM", "fna", "windos", "my computer gets too hot", "mein Computer ist heiss",
            "bild firfox", "rjvgm.nth", "lufter", "zzzzqqqq", "bake bread computer", "tools list", "build", "",
        ];
        for code in ["en", "de", "ru"] {
            index.speak(code);
            for query in queries {
                for kind in [None, Some("tool"), Some("command")] {
                    let found = index.search(query, kind);
                    let names: Vec<_> = found.hits.iter().map(|r| (&r.id, &r.name, &r.aliases, &r.reference)).collect();
                    let _ = writeln!(out, "{query} {kind:?} {:?} {names:?}", found.correction);
                }
                let offered: Vec<_> = index.offer(query).iter().map(|r| r.id.as_str()).collect();
                let _ = writeln!(out, "{offered:?} {:?} {:?}", index.complete(query), index.broad(query));
            }
        }
        for topic in index.topics() {
            let shelf: Vec<_> = index.on_shelf(topic).iter().map(|r| r.id.as_str()).collect();
            let _ = writeln!(out, "{} {shelf:?}", topic.label);
        }
        out
    }

    #[test]
    fn a_prepared_index_answers_exactly_as_the_list_does() {
        let topic = format!("{LIST}topic:heat\ttopic\tMy zebra\t\tzebra\ttool:fan-test|tool:gone\n");
        for list in [LIST, SPOKEN, topic.as_str()] {
            let mut text = Index::open(list).unwrap();
            let mut ready = prepared(list, (7, 7)).unwrap();
            assert_eq!(answers(&mut text), answers(&mut ready));
        }
    }

    /// The things of a list shared out over three lists, each with the languages and the shelves.
    fn shared_out(list: &str) -> Vec<String> {
        let mut parts = vec![String::new(); 3];
        let mut things = 0;
        for line in list.lines() {
            let shelf = line.starts_with("FIELDKIT-FIND") || line.starts_with("lang:") || line.starts_with("topic:");
            for (at, part) in parts.iter_mut().enumerate() {
                if shelf || things % 3 == at {
                    part.push_str(line);
                    part.push('\n');
                }
            }
            things += usize::from(!shelf);
        }
        parts.retain(|part| Index::open(part).is_ok());
        parts
    }

    #[test]
    fn a_list_in_parts_answers_exactly_as_the_whole_one() {
        for list in [LIST, SPOKEN] {
            let parts = shared_out(list);
            assert!(parts.len() > 1);
            // One part from its index, the others from their text.
            let opened = parts.iter().enumerate().map(|(at, part)| match at {
                1 => prepared(part, (7, 7)).unwrap(),
                _ => Index::open(part).unwrap(),
            });
            let (joined, refused) = Index::join(opened.collect());
            assert!(refused.is_empty());
            assert_eq!(answers(&mut Index::open(list).unwrap()), answers(&mut joined.unwrap()));
        }
    }

    #[test]
    fn what_a_caller_did_not_open_is_never_found_completed_or_offered() {
        let public = "FIELDKIT-FIND\t2\ntool:fan\ttool\tfan\tTry the fan\tfan\tx\n";
        let private = "FIELDKIT-FIND\t2\ntool:zebra\ttool\tzebra\tStripes\tfeed the zebra\tx\n";
        let (alone, _) = Index::join(vec![Index::open(public).unwrap()]);
        let alone = alone.unwrap();
        assert!(alone.get("tool:zebra").is_none() && alone.complete("zeb").is_empty());
        for query in ["zebra", "zebar", "feed the zebra", "tool:zebra", "stripes"] {
            let found = alone.search(query, None);
            assert!(found.hits.is_empty() && found.correction.is_none() && alone.offer(query).is_empty(), "{query}");
        }
        let (both, _) = Index::join(vec![Index::open(public).unwrap(), Index::open(private).unwrap()]);
        let both = both.unwrap();
        assert_eq!(both.search("zebar", None).hits[0].id, "tool:zebra");
        assert_eq!((both.complete("zeb"), both.offer("feed the zebra").len()), (vec!["zebra"], 1));
    }

    #[test]
    fn a_part_that_repeats_a_thing_is_refused() {
        let again = "FIELDKIT-FIND\t2\ntool:fan-test\ttool\tother\tx\tzebra\tx\n";
        let (joined, refused) = Index::join(vec![Index::open(LIST).unwrap(), Index::open(again).unwrap()]);
        assert_eq!(refused, [1]);
        assert!(joined.unwrap().search("zebra", None).hits.is_empty());
    }

    #[test]
    fn a_damaged_or_old_prepared_index_is_refused() {
        assert!(prepared(LIST, (7, 8)).is_err());
        let whole = prepare(LIST, (7, 7)).unwrap();
        let open = |bytes: &[u8]| Index::open_prepared(std::sync::Arc::new(Owned::new(bytes)), (7, 7));
        assert!(open(&whole).is_ok());
        for cut in [0, 10, 40, whole.len() / 2, whole.len() - 8] {
            assert!(open(&whole[..cut]).is_err(), "{cut}");
        }
        for at in [0, 33, whole.len() / 2, whole.len() - 1] {
            let mut damaged = whole.clone();
            damaged[at] ^= 1;
            assert!(open(&damaged).is_err(), "{at}");
        }
    }

    #[test]
    fn a_broken_list_is_refused() {
        for bad in ["", "FIELDKIT-FIND\t3\n", "FIELDKIT-FIND\t1\n", "FIELDKIT-FIND\t1\ntool:a\ttool\ta\n"] {
            assert!(Index::open(bad).is_err(), "{bad:?}");
        }
        assert!(Index::open(&format!("{LIST}tool:fan-test\ttool\tx\tx\tx\tx\n")).is_err());
    }

    /// G8.4 (2026-12-09): "archive gate sitrep shown in chat" became "did you mean ... shown in what".
    const REAL_WORDS: &str = "tool:archive-gate\ttool\tarchive-gate\tx\tarchive gate\tx
skill:sitrep\tskill\tsitrep\tReport\tsitrep\tx
tool:hog\ttool\thog\tSlow\twhat slows my computer\tx
tool:show\ttool\tshow\tShow it\tshow\tx
";

    #[test]
    fn a_real_word_is_never_corrected_into_another_one() {
        let index = Index::open(&format!("{LIST}{REAL_WORDS}")).unwrap();
        let found = index.search("archive gate sitrep shown in chat", None);
        assert_eq!(found.correction, None, "a known word was changed");
        // "shown" is one letter from "show", which the list knows: still not changed.
        assert_eq!(index.search("shown", None).correction, None);
        // Never into a little word: "whet" is no "what", which the list has only in a sentence.
        assert_eq!(index.search("whet sitrep", None).correction, None);
    }

    #[test]
    fn under_the_similarity_floor_nothing_is_corrected_and_the_closest_is_said_with_its_score() {
        let index = Index::open(LIST).unwrap();
        let found = index.search("fen", None);
        assert!(found.hits.is_empty() && found.correction.is_none(), "a 3-letter change was made: {:?}", found.correction);
        let (word, score) = found.closest.clone().expect("the closest word");
        assert_eq!(word, "fan");
        assert!((score - 2.0 / 3.0).abs() < 1e-4, "{score}");
        assert!(found.compact_json().contains(",\"closest\":{\"word\":\"fan\",\"score\":0.67}"), "{}", found.compact_json());
        // A swap is above the floor and still corrected.
        assert_eq!(index.search("fna", None).correction.as_deref(), Some("fan"));
        // Something found has no closest.
        assert!(index.search("fan", None).closest.is_none());
    }

    #[test]
    fn a_word_people_say_for_a_job_finds_it_and_is_not_shown_as_a_correction() {
        let index = Index::open(LIST).unwrap();
        let found = index.search("overheating", None);
        assert_eq!(found.hits.first().map(|r| r.id.as_str()), Some("tool:thermal-monitor"));
        assert_eq!(found.correction, None);
    }

    #[test]
    fn asking_how_it_is_used_tells_a_model_to_browse() {
        assert!(Search::how_json().contains("\"status\":\"how\",\"next\":\"browse\""));
    }
}
