use fieldkit_find::{Index, Record};
use std::env;
use std::fs::File;
use std::io::{self, BufRead, Read, Write};
use std::path::PathBuf;
use std::process::{Command, Stdio};

const MAX_SNAPSHOT: u64 = 32 * 1024 * 1024;
const MAX_LINE: u64 = 1026;

fn line(input: &mut impl BufRead) -> io::Result<Option<String>> {
    let mut value = String::new();
    let count = input.take(MAX_LINE).read_line(&mut value)?;
    if count as u64 == MAX_LINE && !value.ends_with('\n') {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "That request is too long. Try a shorter one.",
        ));
    }
    Ok((count > 0).then(|| value.trim().to_owned()))
}

fn inspect(record: &Record, output: &mut impl Write) -> io::Result<()> {
    writeln!(output, "\n{}\n{}", record.name, record.summary)
}

/// What it does, in one line; the internal name only when there is nothing better.
fn label(record: &Record) -> String {
    // A tool with something people say for it is called that; the others are described.
    let named = record.summary.is_empty() || (record.kind == "tool" && record.name.contains(' '));
    let said = if named { &record.name } else { &record.summary };
    if said.chars().count() <= 90 {
        return said.clone();
    }
    let cut: String = said.chars().take(90).collect();
    let end = cut.rfind(' ').unwrap_or(cut.len());
    format!("{}...", &cut[..end])
}

enum Screen<'a> {
    Start,
    Topics,
    /// A list of results: its heading, the results, and the first one shown.
    Results(String, Vec<&'a Record>, usize),
    One(&'a Record),
}

const ROWS: usize = 3;

/// One question at a time. A number picks what is on the screen, anything else is a new search, 0 leaves.
/// Nothing that was found is run: "read" opens its own explanation.
fn guided(
    index: &Index,
    input: &mut impl BufRead,
    output: &mut impl Write,
    read: &dyn Fn(&Record) -> bool,
) -> io::Result<()> {
    let mut trail = vec![Screen::Start];
    writeln!(output, "Find with Fieldkit")?;
    while let Some(screen) = trail.last() {
        writeln!(output)?;
        let mut rows = Vec::<String>::new();
        match screen {
            Screen::Start => {
                writeln!(output, "What do you want to do?")?;
                writeln!(output, "You can write something like: my computer gets too hot\n")?;
                rows.push("See things I can do".into());
            }
            Screen::Topics => {
                writeln!(output, "What is it about?\n")?;
                rows.extend(index.topics().iter().map(|topic| topic.label.clone()));
            }
            Screen::Results(heading, found, from) => {
                writeln!(output, "{heading}\n")?;
                rows.extend(found.iter().skip(*from).take(ROWS).map(|r| label(r)));
                if from + ROWS < found.len() {
                    rows.push("More".into());
                }
            }
            Screen::One(record) => {
                inspect(record, output)?;
                writeln!(output, "Its page: {}\n", record.reference)?;
                rows.push("Read how to use it".into());
            }
        }
        if trail.len() > 1 {
            rows.push("Back".into());
        }
        for (i, row) in rows.iter().enumerate() {
            writeln!(output, "{}. {row}", i + 1)?;
        }
        writeln!(output, "0. Leave")?;
        write!(output, "\nWrite what you want, or choose a number: ")?;
        output.flush()?;
        let Some(typed) = line(input)? else { break };
        if typed == "0" {
            break;
        }
        if typed.is_empty() {
            if !matches!(trail.last(), Some(Screen::Topics)) {
                trail.push(Screen::Topics);
            }
            continue;
        }
        let Ok(number) = typed.parse::<usize>() else {
            let found = index.search(&typed, None);
            let heading = match &found.correction {
                _ if found.hits.is_empty() => format!(
                    "I found nothing close to “{typed}”. Try other words, or press Enter to look around."
                ),
                Some(correction) => format!("For “{typed}” I looked for “{correction}”:"),
                None => format!("For “{typed}”:"),
            };
            trail.push(Screen::Results(heading, found.hits, 0));
            continue;
        };
        if number == 0 || number > rows.len() {
            writeln!(output, "\nThat number is not on the screen.")?;
            continue;
        }
        if trail.len() > 1 && number == rows.len() {
            trail.pop();
            continue;
        }
        let next = match trail.last() {
            Some(Screen::Start) => Screen::Topics,
            Some(Screen::Topics) => {
                let topic = &index.topics()[number - 1];
                Screen::Results(format!("{}:", topic.label), index.on_shelf(topic), 0)
            }
            Some(Screen::Results(heading, found, from)) => match found.get(from + number - 1) {
                Some(record) if number <= ROWS => Screen::One(record),
                _ => Screen::Results(heading.clone(), found.clone(), from + ROWS),
            },
            Some(Screen::One(record)) => {
                writeln!(output)?;
                output.flush()?;
                if !read(record) {
                    writeln!(output, "The explanation did not open here. Type: {}", record.reference)?;
                }
                continue;
            }
            None => break,
        };
        trail.push(next);
    }
    Ok(())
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
    let file = File::open(snapshot)
        .map_err(|err| format!("Could not open the local search list: {err}"))?;
    let mut text = String::new();
    file.take(MAX_SNAPSHOT + 1).read_to_string(&mut text)?;
    let index = Index::open(&text)?;
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    match args.next().as_deref() {
        None => guided(&index, &mut input, &mut output, &|record| {
            // Always this one command, with an ID from the list: what was found is never started from here.
            let Some(python) = &python else { return false };
            Command::new(python)
                .args(["-m", "fieldkit", "find", "--read", &record.id])
                .stdin(Stdio::null())
                .status()
                .is_ok_and(|status| status.success())
        })?,
        Some("--words") => {
            let query = args.collect::<Vec<_>>().join(" ");
            let found = index.search(&query, None);
            if let Some(correction) = &found.correction {
                writeln!(output, "For “{query}”, did you mean “{correction}”?")?;
            }
            for record in &found.hits {
                writeln!(output, "{}  ({})\n    {}\n    NEXT: {}", record.name, record.kind, record.summary, record.reference)?;
            }
            if found.hits.is_empty() {
                writeln!(output, "I couldn't find a close match. Try other words, or run: fieldkit find")?;
            }
        }
        Some("--compact") => writeln!(
            output,
            "{}",
            index
                .search(&args.collect::<Vec<_>>().join(" "), None)
                .compact_json()
        )?,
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
                writeln!(output, "{}", index.search(&query, None).compact_json())?;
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
        let index = Index::open(LIST).unwrap();
        let mut output = Vec::new();
        let opened = std::cell::RefCell::new(Vec::new());
        let read = |record: &Record| {
            opened.borrow_mut().push(record.id.clone());
            true
        };
        guided(&index, &mut typed.as_bytes(), &mut output, &read).unwrap();
        (String::from_utf8(output).unwrap(), opened.into_inner())
    }

    #[test]
    fn browsing_needs_only_numbers_and_back_returns_to_the_same_place() {
        // things I can do, My computer, More, Fourth, read it, back to the second page, back to the first
        let (said, opened) = session("1\n1\n4\n1\n1\n2\n2\n0\n");
        assert_eq!(opened, ["tool:d"], "{said}");
        assert_eq!(said.matches("1. Fourth").count(), 2, "{said}");
        assert_eq!(said.matches("1. Cool the computer").count(), 2, "{said}");
    }

    #[test]
    fn words_search_on_every_screen_and_a_wrong_number_changes_nothing() {
        let (said, opened) = session("computer hot\n9\n1\nlist --all\n0\n");
        assert!(said.contains("not on the screen") && opened.is_empty(), "{said}");
        assert!(said.contains("Its page: fieldkit cards show a"), "{said}");
        assert!(said.contains("nothing close to “list --all”"), "{said}");
    }
}
