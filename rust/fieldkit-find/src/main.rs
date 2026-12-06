use fieldkit_find::{Index, Record};
use std::env;
use std::fs::File;
use std::io::{self, BufRead, Read, Write};
use std::path::PathBuf;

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

fn guided(index: &Index, input: &mut impl BufRead, output: &mut impl Write) -> io::Result<()> {
    writeln!(output, "Find with Fieldkit\n\nWhat do you want to do?")?;
    writeln!(
        output,
        "Try: my computer gets too hot\n\n1. See things I can do"
    )?;
    let mut previous = Vec::<&Record>::new();
    let mut opening = true;
    loop {
        writeln!(output, "\n0. Leave")?;
        write!(
            output,
            "\nWrite what you want, or choose a number shown above: "
        )?;
        output.flush()?;
        let Some(query) = line(input)? else { break };
        if query == "0" {
            break;
        }
        if let Some(record) = query
            .parse::<usize>()
            .ok()
            .and_then(|n| n.checked_sub(1))
            .and_then(|n| previous.get(n))
        {
            inspect(record, output)?;
            continue;
        }
        if query.is_empty() || (opening && query == "1") {
            previous = ["tool", "procedure", "build-recipe"]
                .into_iter()
                .filter_map(|kind| index.browse(kind, 0, 1).next())
                .collect();
        } else {
            let found = index.search(&query, None);
            if let Some(correction) = found.correction {
                writeln!(output, "For “{query}”, did you mean “{correction}”?")?;
            }
            previous = found.hits;
        }
        opening = false;
        if previous.is_empty() {
            writeln!(output, "I couldn't find a close match. Try a few different words, or press Enter to browse.")?;
        } else {
            for (i, record) in previous.iter().enumerate() {
                writeln!(output, "{}. {}", i + 1, record.name)?;
            }
            writeln!(
                output,
                "Choose a number to learn more. Press Enter to browse again."
            )?;
        }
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
    let file = File::open(snapshot)
        .map_err(|err| format!("Could not open the local search list: {err}"))?;
    let mut text = String::new();
    file.take(MAX_SNAPSHOT + 1).read_to_string(&mut text)?;
    let index = Index::open(&text)?;
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    match args.next().as_deref() {
        None => guided(&index, &mut input, &mut output)?,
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
