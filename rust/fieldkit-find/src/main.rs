use fieldkit_find::{open_files, prepare_file, sort_key, Index, Record};
use std::env;
use std::io::{self, BufRead, Read, Write};
use std::path::PathBuf;
use std::process::{Command, Stdio};

const MAX_LINE: u64 = 1026;

/// One typed line. A line that is too long is cut, and the search answers it with nothing found; letters that are not
/// UTF-8 are replaced. Neither one ends the program: the next line is read as usual.
fn line(input: &mut impl BufRead) -> io::Result<Option<String>> {
    let mut value = Vec::new();
    let count = input.by_ref().take(MAX_LINE).read_until(b'\n', &mut value)?;
    if count as u64 == MAX_LINE && !value.ends_with(b"\n") {
        input.skip_until(b'\n')?;
    }
    Ok((count > 0).then(|| String::from_utf8_lossy(&value).trim().to_owned()))
}

/// The sentence written for people, in the language of the screens or in English.
fn plain<'a>(index: &Index, record: &'a Record) -> Option<&'a String> {
    let labels = &record.labels;
    labels.get(&format!("does.{}", index.speaks().0)).or_else(|| labels.get("does.en"))
}

fn inspect(record: &Record, output: &mut impl Write) -> io::Result<()> {
    writeln!(output, "\n{}\n{}", record.name, record.summary)
}

/// What it does, in one line; the internal name only when there is nothing better.
fn label(index: &Index, record: &Record) -> String {
    // A tool with something people say for it is called that; the others are described, in the sentence written
    // for people when there is one.
    let named = record.kind == "tool" && record.name.contains(' ');
    let described = || match plain(index, record) {
        _ if named => &record.name,
        Some(does) => does,
        None if record.summary.is_empty() => &record.name,
        None => &record.summary,
    };
    // On a screen in another language, its sentence comes before the English name (tester, 2026-12-07).
    let code = index.speaks().0;
    let spoken = || (code != "en").then(|| record.labels.get(&format!("does.{code}"))).flatten();
    let said = record.labels.get(code).or_else(spoken).unwrap_or_else(described).trim_end_matches('.');
    let mut letters = said.chars();
    let said: String = letters.next().into_iter().flat_map(char::to_uppercase).chain(letters).collect();
    if said.chars().count() <= 90 {
        return said;
    }
    let cut: String = said.chars().take(90).collect();
    let end = cut.rfind(' ').unwrap_or(cut.len());
    format!("{}...", &cut[..end])
}

fn fill(text: &str, typed: &str, found: &str) -> String {
    text.split("{typed}").map(|part| part.replace("{found}", found)).collect::<Vec<_>>().join(typed)
}

/// "Closest: “fan” (0.67)": what was near when nothing was found, and how near (G3.3). Empty when nothing was near.
fn closest_line(index: &Index, closest: Option<(String, f32)>) -> String {
    closest.map_or(String::new(), |(word, score)| {
        fill(&index.say("closest").replace("{score}", &format!("{score:.2}")), "", &word)
    })
}

/// Positions and IDs, never words of the screen: the same screen can be shown in another language.
#[derive(Clone)]
enum Screen {
    Start,
    Languages,
    Topics,
    Shelf(usize, usize),
    /// What was typed, what was searched instead, the IDs found, and the first one shown.
    Results(String, Option<String>, Vec<String>, usize),
    /// Every tool A to Z: the IDs and the first one shown (15 to a page).
    All(Vec<String>, usize),
    One(String),
}

const ROWS: usize = 3;
const ALL_ROWS: usize = 15;

fn looked_for(index: &Index, typed: String) -> Screen {
    if let Some(topic) = index.broad(&typed) {
        return Screen::Shelf(topic, 0);
    }
    if index.asks_how(&typed) {
        return Screen::Topics;
    }
    let found = index.search(&typed, None);
    let ids = found.hits.iter().map(|r| r.id.clone()).collect();
    Screen::Results(typed, found.correction, ids, 0)
}

/// The one place that opens an explanation, starts a tool and keeps the chosen language.
struct Host<'a> {
    /// Asks for what is missing, and for a yes before anything changes (`fieldkit find --start`). None: opened without Fieldkit.
    start: Option<&'a dyn Fn(&Record, &str)>,
    read: &'a dyn Fn(&Record, &str) -> bool,
    keep: &'a dyn Fn(&str),
    /// A command typed into the menu (`fk plan progress`, `web search panda -n 300`): Fieldkit asks "Run this?" and runs
    /// exactly that. false: it is no command, and the words are a search.
    run: Option<&'a dyn Fn(&str) -> bool>,
    /// `fieldkit undo`: the person typed 9. None: opened without Fieldkit.
    undo: Option<&'a dyn Fn()>,
}

/// Whether what was typed may be a command: `fk` or `fieldkit` in front, or a command's own name (two words, or one
/// word alone). Fieldkit has the last say (`fieldkit find --run-command`): "sync my computers" is a search.
fn may_be_command(index: &Index, typed: &str) -> bool {
    let words: Vec<String> = typed.split_whitespace().map(str::to_lowercase).collect();
    let asked = words.first().is_some_and(|w| w == "fk" || w == "fieldkit");
    let words = if asked { &words[1..] } else { &words[..] };
    let name = |n: usize| format!("command:{}", words[..n].join(" "));
    !words.is_empty()
        && (asked
            || (words.len() >= 2 && index.get(&name(2)).is_some())
            || (words.len() == 1 && index.get(&name(1)).is_some()))
}

/// One numbered line of a screen, as an instruction: "Type 2 for: Language" (a reader with ADHD needs the verb on every
/// line; the words are in the language's data, E10 test 2 finding 11).
fn pick(index: &Index, n: usize, row: &str) -> String {
    index.say("pick").replace("{n}", &n.to_string()).replace("{row}", row)
}

/// Long lines break between words, never inside one: a narrow window (tester, 2026-12-07).
fn wrap(line: &str, width: usize) -> String {
    if width < 20 || line.chars().count() <= width {
        return line.to_owned();
    }
    // A menu line ("Type 1 for: ...", in any language: a number before the first ": ") hangs under its words
    let head: String = line.chars().take(40).collect();
    let menu = head.split_once(": ").is_some_and(|(lead, _)| lead.split(' ').any(|w| !w.is_empty() && w.chars().all(|c| c.is_ascii_digit())));
    let indent = if menu { 4 } else { 0 };
    let (mut done, mut used) = (String::new(), 0);
    for (at, word) in line.split(' ').enumerate() {
        let long = word.chars().count();
        if at > 0 && used + 1 + long > width && used > indent {
            done.push('\n');
            done.push_str(&" ".repeat(indent));
            used = indent;
        } else if at > 0 {
            done.push(' ');
            used += 1;
        }
        done.push_str(word);
        used += long;
    }
    done
}

/// The screens, a whole line at a time through `wrap`.
struct Wrapped<'a, W: Write> {
    out: &'a mut W,
    width: usize,
    held: Vec<u8>,
}

impl<W: Write> Write for Wrapped<'_, W> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.held.extend_from_slice(bytes);
        while let Some(end) = self.held.iter().position(|&b| b == b'\n') {
            let line: Vec<u8> = self.held.drain(..=end).collect();
            writeln!(self.out, "{}", wrap(&String::from_utf8_lossy(&line[..end]), self.width))?;
        }
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        let rest = std::mem::take(&mut self.held);
        write!(self.out, "{}", wrap(&String::from_utf8_lossy(&rest), self.width))?;
        self.out.flush()
    }
}

/// One question at a time. A number picks what is on the screen, anything else is a new search, 0 leaves.
/// Choosing a result only explains it. What was found is started by its own row, and Fieldkit asks before a change.
fn guided(
    index: &mut Index,
    asked: &str,
    input: &mut impl BufRead,
    output: &mut impl Write,
    host: &Host,
) -> io::Result<()> {
    let mut trail = vec![Screen::Start];
    if !asked.is_empty() {
        trail.push(looked_for(index, asked.to_owned()));
    }
    writeln!(output, "{}", index.say("title"))?;
    while let Some(screen) = trail.last().cloned() {
        writeln!(output)?;
        let code = index.speaks().0.to_owned();
        let mut rows = Vec::<String>::new();
        let listed = match &screen {
            Screen::Shelf(topic, from) => Some((index.on_shelf(&index.topics()[*topic]), *from)),
            Screen::Results(_, _, ids, from) | Screen::All(ids, from) => {
                Some((ids.iter().filter_map(|id| index.get(id)).collect(), *from))
            }
            _ => None,
        };
        let size = if matches!(screen, Screen::All(..)) { ALL_ROWS } else { ROWS };
        match &screen {
            Screen::Start => {
                writeln!(output, "{}\n{}\n", index.say("ask"), index.say("example"))?;
                rows.push(index.say("see").into());
                if !index.languages().is_empty() {
                    // Also in English: the person may not read the language that is on.
                    let also = if code == "en" { "" } else { " (Language)" };
                    rows.push(format!("{}{also}: {}", index.say("language"), index.speaks().1));
                }
                rows.push(index.say("alltools").into());
            }
            Screen::Languages => {
                writeln!(output, "{}\n", index.say("language"))?;
                rows.push("English".into());
                rows.extend(index.languages().iter().map(|l| l.name.clone()));
            }
            Screen::All(..) => writeln!(output, "{}\n", index.say("allhead"))?,
            Screen::Topics => {
                writeln!(output, "{}\n", index.say("about"))?;
                rows.extend(index.topics().iter().map(|t| t.labels.get(&code).unwrap_or(&t.label).clone()));
            }
            Screen::Shelf(topic, _) => {
                let topic = &index.topics()[*topic];
                writeln!(output, "{}:\n", topic.labels.get(&code).unwrap_or(&topic.label))?;
            }
            Screen::Results(typed, correction, ids, _) => {
                let words = match correction {
                    _ if ids.is_empty() => "nothing",
                    Some(_) => "corrected",
                    None => "heading",
                };
                writeln!(output, "{}\n", fill(index.say(words), typed, correction.as_deref().unwrap_or_default()))?;
            }
            Screen::One(id) => {
                let record = index.get(id).expect("shown before");
                match plain(index, record) {
                    // The row that led here was the sentence itself: it is not said twice.
                    Some(does) if label(index, record) == does.trim_end_matches('.') => writeln!(output, "{does}\n")?,
                    Some(does) => writeln!(output, "{}\n\n{does}\n", label(index, record))?,
                    None => inspect(record, output)?,
                }
                if plain(index, record).is_none() {
                    writeln!(output)?;
                }
                if startable(record, host) {
                    // A tool that only reads is shown right there; one that changes things is done after a preview.
                    let shown = record.labels.get("start").is_some_and(|how| how == "show");
                    rows.push(index.say(if shown { "show" } else { "start" }).into());
                }
                rows.push(index.say("read").into());
            }
        }
        if let Some((found, from)) = &listed {
            rows.extend(found.iter().skip(*from).take(size).map(|r| label(index, r)));
            if from + size < found.len() {
                rows.push(index.say("more").into());
            }
        }
        if trail.len() > 1 {
            rows.push(index.say("back").into());
        }
        for (i, row) in rows.iter().enumerate() {
            writeln!(output, "{}", pick(index, i + 1, row))?;
        }
        if host.undo.is_some() && rows.len() < 9 {
            writeln!(output, "{}", pick(index, 9, index.say("undo")))?;
        }
        writeln!(output, "{}", pick(index, 0, index.say("leave")))?;
        write!(output, "\nFieldkit menu > {} ", index.say("prompt"))?;
        output.flush()?;
        let Some(typed) = line(input)? else { break };
        if typed == "0" {
            break;
        }
        // 9 takes back the last thing done, on every screen (a number, never a key chord): Fieldkit's own undo has the
        // screen and the keyboard until it is done.
        if typed == "9" && rows.len() < 9 {
            if let Some(undo) = host.undo {
                output.flush()?;
                undo();
            }
            continue;
        }
        if typed.is_empty() {
            if !matches!(screen, Screen::Topics) {
                trail.push(Screen::Topics);
            }
            continue;
        }
        let Ok(number) = typed.parse::<usize>() else {
            // The name of a language changes it on every screen; the place stays.
            if let Some(code) = index.named_language(&typed).map(str::to_owned) {
                index.speak(&code);
                (host.keep)(&code);
                continue;
            }
            if host.run.is_some_and(|run| may_be_command(index, &typed) && run(&typed)) {
                continue;
            }
            trail.push(looked_for(index, typed));
            continue;
        };
        if number == 0 || number > rows.len() {
            let numbers: Vec<String> = (1..=rows.len()).chain(std::iter::once(0)).map(|n| n.to_string()).collect();
            writeln!(output, "\n{}", index.say("only").replace("{numbers}", &numbers.join(", ")))?;
            continue;
        }
        if trail.len() > 1 && number == rows.len() {
            trail.pop();
            continue;
        }
        let picked = listed.and_then(|(found, from)| found.get(from + number - 1).filter(|_| number <= size).map(|r| r.id.clone()));
        let next = match screen {
            Screen::Start if number == 2 && !index.languages().is_empty() => Screen::Languages,
            Screen::Start if number >= 2 => {
                // A to Z by the line a person reads, not by the tool's name behind it (screen sweep, 2026-12-13).
                let mut tools = index.all_of("tool");
                tools.sort_by_cached_key(|r| sort_key(&label(index, r)));
                Screen::All(tools.iter().map(|r| r.id.clone()).collect(), 0)
            }
            Screen::Start => Screen::Topics,
            Screen::Languages => {
                let code = number.checked_sub(2).map_or("en", |at| index.languages()[at].code.as_str()).to_owned();
                index.speak(&code);
                (host.keep)(&code);
                trail.pop();
                continue;
            }
            Screen::Topics => Screen::Shelf(number - 1, 0),
            Screen::Shelf(topic, from) => picked.map_or(Screen::Shelf(topic, from + ROWS), Screen::One),
            Screen::All(ids, from) => picked.map_or(Screen::All(ids, from + size), Screen::One),
            Screen::Results(typed, correction, ids, from) => match picked {
                Some(id) => Screen::One(id),
                None => Screen::Results(typed, correction, ids, from + ROWS),
            },
            Screen::One(id) => {
                let record = index.get(&id).expect("shown before");
                writeln!(output)?;
                output.flush()?;
                if let Some(start) = host.start.filter(|_| number == 1 && startable(record, host)) {
                    start(record, &code);
                    continue;
                }
                if !(host.read)(record, &code) {
                    writeln!(output, "{} {}", index.say("closed"), record.reference)?;
                }
                continue;
            }
        };
        trail.push(next);
    }
    Ok(())
}

/// One short JSON line for a model or a script; a message asking how Find is used is told to browse.
fn answer(index: &Index, query: &str, kind: Option<&str>) -> String {
    if kind.is_none() && index.asks_how(query) {
        return fieldkit_find::Search::how_json().to_owned();
    }
    index.search(query, kind).compact_json()
}

/// Fieldkit says in the list which tools can be started from a screen (`start` in goals.yaml).
fn startable(record: &Record, host: &Host) -> bool {
    host.start.is_some() && record.labels.contains_key("start")
}

/// A program whose output this one reads: no console window of its own on Windows.
fn command(program: &str) -> Command {
    #[allow(unused_mut)]
    let mut command = Command::new(program);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = env::args().skip(1).peekable();
    if matches!(args.peek().map(String::as_str), Some("--help" | "-h")) {
        println!("Find with Fieldkit\n\nOpen fieldkit-find and tell it what you want to do.");
        return Ok(());
    }
    let snapshot = if args.peek().map(String::as_str) == Some("--snapshot") {
        args.next();
        PathBuf::from(args.next().ok_or("--snapshot needs a file")?)
    } else {
        env::current_exe()?.with_file_name("fieldkit-find.tsv")
    };
    // The Python that started this program, to open an explanation with the same Fieldkit.
    let python = if args.peek().map(String::as_str) == Some("--python") {
        args.next();
        args.next()
    } else {
        None
    };
    // The language of the screens, and the file that remembers another choice.
    // English unless a person chose: the computer's own language (LANG, LC_*) never decides.
    let mut language = env::var("FIELDKIT_LANG").unwrap_or_default();
    let mut remember = None;
    let mut kind = None;
    while let Some(option) = args.next_if(|a| a == "--lang" || a == "--lang-file" || a == "--kind") {
        let value = args.next().ok_or("--lang, --lang-file and --kind need a value")?;
        match option.as_str() {
            "--lang" => language = value,
            "--kind" => kind = Some(value),
            _ => remember = Some(PathBuf::from(value)),
        }
    }
    // Further parts or layers of the list, only those this caller names: nothing else is looked for.
    let mut layers = Vec::new();
    while args.next_if(|a| a == "--layer").is_some() {
        layers.push(PathBuf::from(args.next().ok_or("--layer needs a file")?));
    }
    // Fieldkit asks for this when the list has changed: the next searches then read no list at all.
    if args.next_if(|a| a == "--prepare").is_some() {
        for list in std::iter::once(&snapshot).chain(&layers) {
            prepare_file(list)?;
        }
        return Ok(());
    }
    let (mut index, left) = open_files(&snapshot, &layers)?;
    for path in left {
        eprintln!("Find with Fieldkit: this part of the list was left out: {}", path.display());
    }
    index.speak(&language);
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let option = args.next();
    match option.as_deref() {
        // With words: the same screens, with the first question already answered.
        None | Some("--guided") => {
            let asked = args.collect::<Vec<_>>().join(" ");
            let read = |record: &Record, code: &str| {
                let Some(python) = &python else { return false };
                let page = command(python)
                    .args(["-m", "fieldkit", "find", "--read", &record.id, code])
                    .env("PYTHONIOENCODING", "utf-8")
                    // The page is shown to a person on these screens: in plain words.
                    .env("FIELDKIT_PLAIN_PAGE", "1")
                    .stdin(Stdio::null())
                    .output();
                page.is_ok_and(|page| page.status.success() && io::stdout().write_all(&page.stdout).is_ok())
            };
            let keep = |code: &str| {
                if let Some(path) = &remember {
                    let was = std::fs::read_to_string(path).ok();
                    // Not kept is not an error: the choice holds until the person leaves.
                    let _ = std::fs::write(path, code);
                    // The change goes into the action journal, so `U` can put the old language back.
                    if let (Some(python), true) = (&python, was.as_deref() != Some(code)) {
                        let mut note = command(python);
                        note.args(["-m", "fieldkit", "undo", "--note-setting"]).arg(path);
                        if let Some(old) = &was {
                            note.arg("--was").arg(old);
                        }
                        let words = format!("you changed the language to {code}");
                        let _ = note.arg("--words").arg(words).stdin(Stdio::null()).output();
                    }
                }
            };
            // The questions are Fieldkit's: it has the screen and the keyboard until it is done.
            let start = |record: &Record, code: &str| {
                let python = python.as_deref().unwrap_or_default();
                let tool = ["-m", "fieldkit", "find", "--start", &record.id, code];
                let _ = Command::new(python).args(tool).env("FIELDKIT_QUIET", "1").status();
            };
            let start: Option<&dyn Fn(&Record, &str)> = if python.is_some() { Some(&start) } else { None };
            let undo = || {
                let python = python.as_deref().unwrap_or_default();
                let _ = Command::new(python).args(["-m", "fieldkit", "undo"]).env("FIELDKIT_QUIET", "1").status();
            };
            let undo: Option<&dyn Fn()> = if python.is_some() { Some(&undo) } else { None };
            // The question and the run are Fieldkit's too; its exit code 4 says "that is no command".
            let run = |typed: &str| {
                let python = python.as_deref().unwrap_or_default();
                let said = Command::new(python).args(["-m", "fieldkit", "find", "--run-command", typed]).status();
                said.is_ok_and(|status| status.code() != Some(4))
            };
            let run: Option<&dyn Fn(&str) -> bool> = if python.is_some() { Some(&run) } else { None };
            let width = env::var("FIELDKIT_WIDTH").ok().and_then(|w| w.parse().ok()).unwrap_or(0);
            let mut screens = Wrapped { out: &mut output, width, held: Vec::new() };
            guided(&mut index, &asked, &mut input, &mut screens, &Host { start, read: &read, keep: &keep, run, undo })?;
            screens.flush()?
        }
        Some("--words") => {
            let query = args.collect::<Vec<_>>().join(" ");
            let found = index.search(&query, kind.as_deref());
            if let Some(correction) = &found.correction {
                writeln!(output, "{}", fill(index.say("maybe"), &query, correction))?;
            }
            for record in &found.hits {
                if let Some(label) = record.labels.get(index.speaks().0) {
                    writeln!(output, "{label}")?;
                }
                let does = plain(&index, record).unwrap_or(&record.summary);
                writeln!(output, "{}  ({})\n    {does}\n    NEXT: {}", record.name, record.kind, record.reference)?;
            }
            if found.hits.is_empty() {
                writeln!(output, "{}", index.say("none"))?;
                let near = closest_line(&index, found.closest.clone());
                if !near.is_empty() {
                    writeln!(output, "{near}")?;
                }
            }
        }
        Some("--compact") => {
            let query = args.collect::<Vec<_>>().join(" ");
            writeln!(output, "{}", answer(&index, &query, kind.as_deref()))?
        }
        // For the shells: what the last word may become, one per line.
        Some("--complete") => {
            for word in index.complete(&args.last().unwrap_or_default()) {
                writeln!(output, "{word}")?;
            }
        }
        Some("--inspect") => {
            let id = args.next().ok_or("--inspect needs a result ID")?;
            if args.next().is_some() {
                return Err("--inspect takes one result ID.".into());
            }
            let record = index
                .get(&id)
                .ok_or("That result is not in the local search list.")?;
            inspect(record, &mut output)?;
            writeln!(output, "Reference: {}", record.reference)?;
        }
        Some("--stdio") if args.next().is_none() => {
            while let Some(query) = line(&mut input)? {
                writeln!(output, "{}", answer(&index, &query, kind.as_deref()))?;
                output.flush()?;
            }
        }
        Some(_) => return Err("Open fieldkit-find without options for guided search.".into()),
    }
    Ok(())
}

fn main() -> std::process::ExitCode {
    match run() {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("Find with Fieldkit: {err}");
            std::process::ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIST: &str = "FIELDKIT-FIND\t1
tool:a\ttool\ta\tCool the computer\tmy computer is hot\tfieldkit cards show a
tool:b\ttool\tb\tSecond\tb\tfieldkit cards show b
tool:c\ttool\tc\tThird\tc\tfieldkit cards show c
tool:d\ttool\td\tFourth\td\tfieldkit cards show d
topic:pc\ttopic\tMy computer\t\t\ttool:a|tool:b|tool:c|tool:d
";

    fn session(typed: &str) -> (String, Vec<String>) {
        session_on(LIST, typed)
    }

    fn session_on(list: &str, typed: &str) -> (String, Vec<String>) {
        let mut index = Index::open(list).unwrap();
        let mut output = Vec::new();
        let opened = std::cell::RefCell::new(Vec::new());
        let read = |record: &Record, _: &str| {
            opened.borrow_mut().push(record.id.clone());
            true
        };
        let keep = |code: &str| opened.borrow_mut().push(format!("keep {code}"));
        let start = |record: &Record, _: &str| opened.borrow_mut().push(format!("start {}", record.id));
        let undo = || opened.borrow_mut().push("undo".to_owned());
        let ran = std::cell::RefCell::new(Vec::new());
        let run = |typed: &str| {
            ran.borrow_mut().push(typed.to_owned());
            typed.contains("plan")
        };
        let host = Host { start: Some(&start), read: &read, keep: &keep, run: Some(&run), undo: Some(&undo) };
        guided(&mut index, "", &mut typed.as_bytes(), &mut output, &host).unwrap();
        (String::from_utf8(output).unwrap(), opened.into_inner())
    }

    #[test]
    fn an_odd_line_does_not_end_the_program() {
        let mut typed = vec![b'a'; 5000];
        typed.extend_from_slice(b"\ncool \xff\ncool\n");
        let mut input = typed.as_slice();
        let long = line(&mut input).unwrap().unwrap();
        assert_eq!(long.len() as u64, MAX_LINE, "only the start of a long line is kept");
        assert!(Index::open(LIST).unwrap().search(&long, None).hits.is_empty());
        assert_eq!(line(&mut input).unwrap().as_deref(), Some("cool \u{fffd}"));
        assert_eq!(line(&mut input).unwrap().as_deref(), Some("cool"));
        assert_eq!(line(&mut input).unwrap(), None);
    }

    #[test]
    fn browsing_needs_only_numbers_and_back_returns_to_the_same_place() {
        // things I can do, My computer, More, Fourth, read it, back to the second page, back to the first
        let (said, opened) = session("1\n1\n4\n1\n1\n2\n2\n0\n");
        assert_eq!(opened, ["tool:d"], "{said}");
        assert_eq!(said.matches("Type 1 for: Fourth").count(), 2, "{said}");
        assert_eq!(said.matches("Type 1 for: Cool the computer").count(), 2, "{said}");
    }

    #[test]
    fn the_language_changes_by_number_or_by_its_name_and_the_place_stays() {
        let list = LIST.replace("FIND\t1\n", "FIND\t2\nlang:ro\tlang\tRomână\t\task=Ce vrei?|heading=Pentru „{typed}”:|back=Înapoi|language=Limba\t\t\n")
            .replace("show a\n", "show a\tro=răcește calculatorul|does.en=It cools.|does.ro=Răcește.\n");
        let (said, kept) = session_on(&list, "2\n2\n0\n");
        assert!(said.contains("Type 2 for: Language: English") && said.contains("Ce vrei?") && said.contains("Type 2 for: Limba (Language): Română"), "{said}");
        assert_eq!(kept, ["keep ro"]);
        let (said, _) = session_on(&list, "computer hot\n1\nromana\n0\n");
        assert!(said.contains("\nIt cools.\n\nType 1 for: ") && said.contains("Răcește calculatorul\n\nRăcește.\n"), "{said}");
        assert!(!said.contains("Cool the computer\nCool"), "{said}");
        let (said, kept) = session_on(&list, "computer hot\nromana\nenglish\n0\n");
        assert!(said.contains("Pentru „computer hot”:\n\nType 1 for: Răcește calculatorul\n"), "{said}");
        assert_eq!(said.matches("For “computer hot”:").count(), 2, "{said}");
        assert_eq!(kept, ["keep ro", "keep en"]);
    }

    #[test]
    fn only_its_own_row_starts_a_tool_and_only_one_that_the_list_allows() {
        let list = LIST.replace("FIND\t1\n", "FIND\t2\n").replace("show a\n", "show a\tstart=1\n");
        let (said, opened) = session_on(&list, "computer hot\n1\n1\n2\n3\n0\n");
        assert_eq!(opened, ["start tool:a", "tool:a"], "{said}");
        let (said, opened) = session_on(&list, "second\n1\n1\n0\n");
        assert!(!said.contains("Do it now"), "{said}");
        assert_eq!(opened, ["tool:b"]);
    }

    #[test]
    fn nine_takes_back_the_last_thing_on_every_screen_and_the_menu_offers_it() {
        let (said, opened) = session("9
1
9
0
");
        assert!(said.contains("Type 9 for: Undo something I just did"), "{said}");
        assert_eq!(opened.iter().filter(|x| *x == "undo").count(), 2, "{opened:?}");
    }

    #[test]
    fn a_broad_word_shows_its_shelf_and_more_words_search() {
        let list = LIST.replace("My computer\t\t\t", "My computer\t\tlaptop pc\t");
        let (said, _) = session_on(&list, "Laptop\n0\n");
        assert!(said.contains("My computer:\n\nType 1 for: Cool the computer\n"), "{said}");
        let (said, _) = session_on(&list, "laptop fourth\n0\n");
        assert!(!said.contains("My computer:"), "{said}");
    }

    #[test]
    fn asking_how_it_works_shows_what_it_can_do_and_a_question_about_a_tool_still_searches() {
        // The owner's two sentences (qwen.4 trial, 2026-12-09): nothing found, and a wrong tool.
        let list = LIST.replace("FIND\t1\n", "FIND\t2\nlang:ro\tlang\tRomână\tvreau vad sa\thow=cum funcționează;cum se folosește|about=Despre ce este vorba?\t\t\n");
        for asked in ["vreau sa vad cum functioneaza", "cum se foloseste", "how does it work", "help"] {
            let (said, _) = session_on(&list, &format!("romana\n{asked}\n0\n"));
            assert!(said.contains("Despre ce este vorba?\n\nType 1 for: My computer\n"), "{asked}: {said}");
        }
        let (said, _) = session_on(&list, "how to use the computer hot\n0\n");
        assert!(said.contains("Type 1 for: Cool the computer") && !said.contains("What is it about?"), "{said}");
    }

    #[test]
    fn every_tool_is_a_to_z_by_the_line_shown() {
        let (said, _) = session("2\n0\n");
        assert!(said.contains("Type 1 for: Cool the computer\nType 2 for: Fourth\nType 3 for: Second\nType 4 for: Third\n"), "{said}");
    }

    #[test]
    fn a_narrow_window_breaks_lines_between_words() {
        assert_eq!(wrap("Type 1 for: one two three four five six", 20), "Type 1 for: one two\n    three four five\n    six");
        assert_eq!(wrap("short", 20), "short");
        let mut said = Vec::new();
        let mut screens = Wrapped { out: &mut said, width: 20, held: Vec::new() };
        write!(screens, "alpha beta gamma delta\nWrite a number: ").unwrap();
        screens.flush().unwrap();
        assert_eq!(String::from_utf8(said).unwrap(), "alpha beta gamma\ndelta\nWrite a number: ");
    }

    #[test]
    #[cfg(target_pointer_width = "64")]
    fn a_list_above_32_mb_opens() {
        use fieldkit_find::MAX_SNAPSHOT;
        let list = format!("{LIST}tool:e\ttool\te\t{}\te\tfieldkit cards show e\n", "word ".repeat(7_000_000));
        assert!(list.len() > 32 * 1024 * 1024 && list.len() < MAX_SNAPSHOT);
        assert!(Index::open(&list).is_ok_and(|index| index.get("tool:e").is_some()));
    }

    #[test]
    fn what_was_typed_is_never_read_as_a_place_to_fill() {
        assert_eq!(fill("a {typed} b {found}", "{found}", "x"), "a {found} b x");
    }

    #[test]
    fn words_search_on_every_screen_and_a_wrong_number_changes_nothing() {
        let (said, opened) = session("computer hot\n7\n1\nlist --all\n0\n");
        assert!(said.contains("Type one of these: 1, ") && opened.is_empty(), "{said}");
        assert!(!said.contains("fieldkit cards"), "a command to copy: {said}");
        assert!(said.contains("nothing close to “list --all”"), "{said}");
    }
}
