//! Read-only discovery over a validated local capability snapshot.
use std::borrow::Cow;
use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fmt::Write;

#[cfg(target_arch = "wasm32")]
mod wasm;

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
}

/// A shelf of the browse menu: a plain label and the IDs on it.
pub struct Topic {
    pub label: String,
    pub labels: HashMap<String, String>,
    pub ids: Vec<String>,
    broad: BTreeSet<String>,
}

pub struct Index {
    records: Vec<Record>,
    topics: Vec<Topic>,
    ids: HashMap<String, usize>,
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

fn key(value: &str) -> String {
    tokens(value).collect::<Vec<_>>().join(" ")
}

/// Words that say nothing about the job, in English and Romanian.
const LITTLE_WORDS: &[&str] = &[
    "a",
    "ai",
    "al",
    "ale",
    "am",
    "an",
    "and",
    "as",
    "at",
    "be",
    "can",
    "care",
    "ce",
    "cu",
    "cum",
    "da",
    "de",
    "din",
    "do",
    "dude",
    "e",
    "este",
    "eu",
    "fac",
    "fi",
    "for",
    "from",
    "get",
    "give",
    "help",
    "how",
    "i",
    "imi",
    "in",
    "is",
    "it",
    "just",
    "kind",
    "la",
    "le",
    "like",
    "ma",
    "me",
    "mea",
    "meu",
    "mi",
    "my",
    "need",
    "niste",
    "o",
    "of",
    "on",
    "or",
    "pe",
    "pentru",
    "please",
    "sa",
    "se",
    "si",
    "some",
    "something",
    "sunt",
    "that",
    "the",
    "thing",
    "things",
    "this",
    "to",
    "tool",
    "tools",
    "un",
    "una",
    "unde",
    "va",
    "vrea",
    "vreau",
    "wanna",
    "want",
    "what",
    "why",
    "with",
    "you",
    "your",
];

/// The same for English alone: in another language they may say something ("so" is "sound" in Catalan).
const ENGLISH_LITTLE_WORDS: &str =
    "are been did does had has have its now really so there today too very was were when where";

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
    exact: HashMap<String, Vec<usize>>,
    words: BTreeMap<String, Vec<(usize, u16)>>,
    spellings: HashMap<String, Vec<String>>,
    little: BTreeSet<String>,
}

impl Layer {
    fn add(&mut self, id: usize, names: &[&str], summary: &str) {
        let mut weights = HashMap::new();
        for name in names {
            let phrase = key(name);
            if !phrase.is_empty() {
                let ids = self.exact.entry(phrase).or_default();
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
            self.words.entry(word).or_default().push((id, weight));
        }
    }

    /// Whether this layer can change the answer. A language that has none of the words, as they are or misspelt, says
    /// the same as English, and most searches touch one or two languages.
    fn touches(&self, query: &str) -> bool {
        self.exact.contains_key(&key(query))
            || tokens(query).any(|word| {
                let chars: Vec<_> = word.chars().collect();
                let longer = self.words.range(word.clone()..).next();
                self.little.contains(&word)
                    || longer.is_some_and(|(other, _)| other.starts_with(&word))
                    || self.spellings.contains_key(&word)
                    || deletes(&chars).any(|part| self.spellings.contains_key(&part) || self.words.contains_key(&part))
                    || (2..=3).any(|cut| {
                        chars.len() > cut && self.words.contains_key(&chars[..chars.len() - cut].iter().collect::<String>())
                    })
            })
    }

    fn finish(&mut self) {
        for (word, hits) in &self.words {
            let chars: Vec<_> = word.chars().collect();
            if (2..=33).contains(&chars.len()) && hits.iter().any(|&(_, weight)| weight == 8) {
                for signature in deletes(&chars).collect::<BTreeSet<_>>() {
                    self.spellings.entry(signature).or_default().push(word.clone());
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
    ("prompt", "Write what you want, or choose a number:"),
    ("heading", "For “{typed}”:"),
    ("corrected", "For “{typed}” I looked for “{found}”:"),
    ("nothing", "I found nothing close to “{typed}”. Try other words, or press Enter to look around."),
    ("wrong", "That number is not on the screen."),
    ("start", "Do it now"),
    ("read", "Read how to use it"),
    ("closed", "The explanation did not open here. Type:"),
    ("language", "Language"),
    ("maybe", "For “{typed}”, did you mean “{found}”?"),
    ("none", "I couldn't find a close match. Try other words, or run: fieldkit find"),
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
        let mut index = Self {
            records: Vec::new(),
            topics: Vec::new(),
            ids: HashMap::new(),
            languages: Vec::new(),
            layers: vec![Layer { little: tokens(ENGLISH_LITTLE_WORDS).collect(), ..Layer::default() }],
            language: 0,
        };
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
            // "ro=first phrase;second|es=...": the first phrase is the label in that language.
            let said: HashMap<String, Vec<String>> = fields
                .get(6)
                .into_iter()
                .flat_map(|cell| cell.split('|'))
                .filter_map(|part| part.split_once('='))
                .map(|(code, phrases)| (code.to_owned(), phrases.split(';').map(str::to_owned).collect()))
                .collect();
            let labels = said.iter().map(|(code, phrases)| (code.clone(), phrases[0].clone())).collect();
            match fields[1] {
                "lang" => {
                    index.languages.push(Language {
                        code: fields[0]["lang:".len()..].into(),
                        name: fields[2].into(),
                        say: fields[4]
                            .split('|')
                            .filter_map(|part| part.split_once('='))
                            .map(|(k, v)| (k.to_owned(), v.to_owned()))
                            .collect(),
                    });
                    index.layers.push(Layer { little: tokens(fields[3]).collect(), ..Layer::default() });
                }
                "topic" => index.topics.push(Topic {
                    label: fields[2].into(),
                    labels,
                    broad: tokens(fields[4]).collect(),
                    ids: fields[5].split('|').map(str::to_owned).collect(),
                }),
                _ => {
                    index.add(Record {
                        id: fields[0].into(),
                        kind: fields[1].into(),
                        name: fields[2].into(),
                        summary: fields[3].into(),
                        aliases: fields[4]
                            .split('|')
                            .filter(|s| !s.is_empty())
                            .map(str::to_owned)
                            .collect(),
                        reference: fields[5].into(),
                        labels,
                    });
                    waiting.push((index.records.len() - 1, said));
                }
            }
        }
        if index.records.is_empty() {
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
        Ok(index)
    }

    fn add(&mut self, record: Record) {
        let id = self.records.len();
        self.ids.insert(record.id.clone(), id);
        let names: Vec<_> =
            std::iter::once(record.name.as_str()).chain(record.aliases.iter().map(String::as_str)).collect();
        self.layers[0].add(id, &names, &record.summary);
        self.records.push(record);
    }

    pub fn get(&self, id: &str) -> Option<&Record> {
        self.ids.get(id).map(|&position| &self.records[position])
    }

    pub fn topics(&self) -> &[Topic] {
        &self.topics
    }

    /// The shelf of one broad word ("LLM", "laptop"): what to do with it is the next question, not a guess.
    pub fn broad(&self, query: &str) -> Option<usize> {
        let words: Vec<_> = tokens(query).collect();
        self.topics.iter().position(|topic| words.len() == 1 && topic.broad.contains(&words[0]))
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
            let words = self.layers[layer].words.range(prefix.clone()..);
            let mut words: Vec<_> = words
                .take_while(|(word, _)| word.starts_with(&prefix))
                .map(|(word, hits)| (hits.iter().filter(|&&(_, weight)| weight == 8).count(), word.as_str()))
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
        View { records: &self.records, own: &self.layers[layer], base: (layer > 0).then(|| &self.layers[0]), every_word: false }
    }

    /// The words may be in any language of the list, whatever the language of the screens. The language that knows most
    /// of them answers; between equals, the one of the screens, then English.
    pub fn search(&self, query: &str, kind: Option<&str>) -> Search<'_> {
        if query.len() > MAX_QUERY {
            return Search { hits: Vec::new(), correction: None };
        }
        if let Some(record) = self
            .get(query.trim())
            .filter(|r| kind.is_none_or(|k| k == r.kind))
        {
            return Search { hits: vec![record], correction: None };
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
        best.1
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
                let rare = said.intersection(&named).any(|word| view.named(word, None) <= RARE);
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
    records: &'a [Record],
    own: &'a Layer,
    base: Option<&'a Layer>,
    every_word: bool,
}

impl<'a> View<'a> {
    fn layers(&self) -> impl Iterator<Item = &'a Layer> {
        std::iter::once(self.own).chain(self.base)
    }

    fn meaningful(&self, word: &str) -> bool {
        !LITTLE_WORDS.contains(&word) && (self.every_word || !self.own.little.contains(word))
    }

    fn known(&self, word: &str) -> bool {
        self.layers().any(|layer| layer.words.contains_key(word))
    }

    /// The things that have the word, each once, in the order of the list.
    fn postings(&self, word: &str) -> Cow<'a, [(usize, u16)]> {
        let mut lists = self.layers().filter_map(|layer| layer.words.get(word));
        match (lists.next(), lists.next()) {
            (None, _) => Cow::Borrowed(&[]),
            (Some(one), None) => Cow::Borrowed(one),
            (Some(one), Some(other)) => {
                let mut all = [one.as_slice(), other].concat();
                all.sort_unstable_by_key(|&(id, weight)| (id, Reverse(weight)));
                all.dedup_by_key(|(id, _)| *id);
                Cow::Owned(all)
            }
        }
    }

    /// How many things have the word in their name.
    fn named(&self, word: &str, kind: Option<&str>) -> usize {
        let hits = self.postings(word);
        hits.iter()
            .filter(|&&(id, weight)| weight == 8 && kind.is_none_or(|k| k == self.records[id].kind))
            .count()
    }

    fn search(&self, query: &str, kind: Option<&str>) -> (Fit, Search<'a>) {
        let words: BTreeSet<_> = tokens(query).filter(|word| self.meaningful(word)).collect();
        let (fit, hits) = self.rank(query, &words, kind);
        let repairs: Vec<(String, Option<String>, bool)> = tokens(query)
            .enumerate()
            .map(|(position, word)| {
                let wrong = position < 24 && words.contains(&word) && !self.known(&word);
                let repair = wrong
                    .then(|| {
                        self.spelling(&word, kind)
                            .or_else(|| self.other_ending(&word))
                            .or_else(|| self.undoubled(&word, kind))
                    })
                    .flatten();
                (word, repair, wrong)
            })
            .collect();
        // Beside a word nothing is known about, a very short word is not changed either: "coc o prajitura" (bake a
        // cake) is no request about a "doc".
        let lost = repairs.iter().any(|(_, repair, wrong)| *wrong && repair.is_none());
        let corrected: Vec<_> = repairs
            .into_iter()
            .map(|(word, repair, _)| match repair {
                Some(repair) if !(lost && word.chars().count() < 4) => repair,
                _ => word,
            })
            .collect();
        let repaired_query = corrected.join(" ");
        let correction = (repaired_query != key(query)).then_some(repaired_query);
        if let Some(phrase) = &correction {
            let corrected_words = corrected
                .into_iter()
                .filter(|word| self.meaningful(word))
                .collect();
            let (fit, alternatives) = self.rank(phrase, &corrected_words, kind);
            if !alternatives.is_empty() {
                return ((fit.0, fit.1, false), Search { hits: alternatives, correction });
            }
        }
        (fit, Search { hits, correction: None })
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
                for &(id, weight) in postings.iter() {
                    note(id, 0, 1, u32::from(weight) * rarity);
                }
            }
        }
        let phrase = key(query);
        for id in self.layers().filter_map(|layer| layer.exact.get(&phrase)).flatten() {
            note(*id, 1, 0, 0);
        }
        touched.retain(|id| kind.is_none_or(|k| k == self.records[*id].kind));
        let best = touched.iter().map(|id| scores[*id]).max().unwrap_or_default();
        // One word out of three or more is a guess, and a wrong answer costs more than none.
        let guess = usize::from(best.1) * 2 < words.len();
        let fit = (best.0 > 0, best.1, true);
        // Somebody's whole phrase is the answer; a long text that happens to have the same words is not.
        let phrase_only = guess || (fit.0 && words.len() > 1);
        touched.retain(|id| scores[*id].0 > 0 || (!phrase_only && scores[*id].1 >= best.1));
        let order = |a: &usize, b: &usize| {
            // Between equals, what somebody described in plain words in other languages too, then the name.
            let (one, other) = (&self.records[*a], &self.records[*b]);
            // A command's sentence (`does.`) is read, never ranked: with it a command would tie with its tool.
            let bare = |r: &Record| {
                r.labels.keys().all(|key| r.kind == "command" && key.starts_with("does."))
            };
            let described = bare(one).cmp(&bare(other));
            scores[*b].cmp(&scores[*a]).then(described).then_with(|| one.id.cmp(&other.id))
        };
        if touched.len() > LIMIT {
            touched.select_nth_unstable_by(LIMIT - 1, order);
            touched.truncate(LIMIT);
        }
        touched.sort_unstable_by(order);
        let records = touched.into_iter().map(|id| &self.records[id]).collect();
        (fit, records)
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
                .range(word.to_owned()..)
                .map(|(other, _)| other)
                .take_while(|other| other.starts_with(word))
                .filter(|other| other.chars().count() <= length + 3)
                .cloned()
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
                if let Some(entries) = layer.spellings.get(&signature) {
                    candidates.extend(entries.iter().take(32).cloned());
                }
            }
            if self.known(&signature) {
                candidates.insert(signature);
            }
        }
        // Two words one edit away ("windos": window, windows): the one more things are called by.
        candidates
            .into_iter()
            .filter(|candidate| one_edit(&input, &candidate.chars().collect::<Vec<_>>()))
            .map(|candidate| (self.named(&candidate, kind), candidate))
            .filter(|(named, _)| *named > 0)
            .max_by(|(a, x), (b, y)| a.cmp(b).then_with(|| y.cmp(x)))
            .map(|(_, candidate)| candidate)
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
        format!("{{\"v\":1,\"status\":\"{status}\",\"next\":\"{next}\",\"results\":[{results}]}}")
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

    #[test]
    fn a_broken_list_is_refused() {
        for bad in ["", "FIELDKIT-FIND\t3\n", "FIELDKIT-FIND\t1\n", "FIELDKIT-FIND\t1\ntool:a\ttool\ta\n"] {
            assert!(Index::open(bad).is_err(), "{bad:?}");
        }
        assert!(Index::open(&format!("{LIST}tool:fan-test\ttool\tx\tx\tx\tx\n")).is_err());
    }
}
