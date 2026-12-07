//! How long a search takes inside a program that keeps the list open, on the real list and on larger made-up ones:
//! cargo run --release --example speed -- LIST [COPIES ...]
use fieldkit_find::Index;
use std::time::Instant;

const QUERIES: [&str; 12] = [
    "tool:hog",
    "SITREP",
    "my computer gets too hot",
    "firfox bild windos",
    "dude i wanna make my computer faster",
    "word file safe to send",
    "calculatorul se incinge",
    "mein rechner ist langsam",
    "rjvgm.nth njhvjpbn",
    "fna",
    "build",
    "bake a chocolate cake tomorrow",
];

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let list = std::fs::read_to_string(args.next().ok_or("speed LIST [COPIES ...]")?)?;
    let (head, rows) = list.split_once('\n').ok_or("an empty list")?;
    let mut sizes = args.map(|n| n.parse()).collect::<Result<Vec<usize>, _>>()?;
    sizes.insert(0, 1);
    println!("records\topen ms\tp50 us\tp99 us\tmax us\tslowest");
    for copies in sizes {
        let mut text = format!("{head}\n{rows}");
        for copy in 1..copies {
            for row in rows.lines().filter(|row| !row.starts_with("lang:") && !row.starts_with("topic:")) {
                // Another thing with its own name, and the same words around it.
                let mut cells = row.split('\t');
                let (id, kind, name) = (cells.next().unwrap_or(""), cells.next().unwrap_or(""), cells.next().unwrap_or(""));
                let rest = cells.collect::<Vec<_>>().join("\t");
                text += &format!("{id}-x{copy}\t{kind}\t{name} x{copy}\t{rest}\n");
            }
        }
        let started = Instant::now();
        let index = Index::open(&text)?;
        let open = started.elapsed().as_millis();
        let mut times = Vec::new();
        for round in 0..210 {
            for query in QUERIES {
                let started = Instant::now();
                let size = std::hint::black_box(index.search(query, None).compact_json()).len();
                if round >= 10 && size > 0 {
                    times.push((started.elapsed().as_nanos() as f64 / 1000.0, query));
                }
            }
        }
        times.sort_by(|a, b| a.0.total_cmp(&b.0));
        let at = |part: usize| times[(times.len() * part / 100).min(times.len() - 1)].0;
        let slowest = times[times.len() - 1];
        println!("{}\t{open}\t{:.1}\t{:.1}\t{:.1}\t{}", text.lines().count() - 1, at(50), at(99), slowest.0, slowest.1);
    }
    Ok(())
}
