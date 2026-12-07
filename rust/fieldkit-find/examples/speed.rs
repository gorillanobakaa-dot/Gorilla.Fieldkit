//! How long a search takes inside a program that keeps the list open, on the real list and on larger made-up ones:
//! cargo run --release --example speed -- LIST [COPIES ...]
//! Each size is measured three times in the same run: read from the text, from its prepared index, and shared out
//! over three lists, each with its own index.
use fieldkit_find::{open_file, open_files, prepare_file, Index};
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
use std::time::Instant;

/// Counts what is on the heap, so the memory of an open list can be said on every system.
struct Counting;
static HELD: AtomicUsize = AtomicUsize::new(0);

unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        HELD.fetch_add(layout.size(), Relaxed);
        unsafe { System.alloc(layout) }
    }
    unsafe fn dealloc(&self, pointer: *mut u8, layout: Layout) {
        HELD.fetch_sub(layout.size(), Relaxed);
        unsafe { System.dealloc(pointer, layout) }
    }
}

#[global_allocator]
static HEAP: Counting = Counting;

const AT_ONCE: usize = 8;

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
    println!("records\tfrom\tprepare ms\tfile MB\topen ms\tindex MB\tp50 us\tp99 us\tmax us\t{AT_ONCE} at once p99 us\tsearches/s\tslowest");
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
        let folder = std::env::temp_dir().join(format!("fieldkit-find-speed-{}", std::process::id()));
        std::fs::create_dir_all(&folder)?;
        let file = folder.join("list.tsv");
        std::fs::write(&file, &text)?;
        let mut answers = Vec::new();
        let shelf = |row: &str| row.starts_with("lang:") || row.starts_with("topic:");
        let thirds: Vec<_> = (0..3).map(|at| folder.join(format!("part{at}.tsv"))).collect();
        for (at, third) in thirds.iter().enumerate() {
            let rows = text.lines().skip(1).enumerate().filter(|(n, row)| shelf(row) || n % 3 == at);
            let rows: Vec<_> = rows.map(|(_, row)| row).collect();
            std::fs::write(third, format!("{head}\n{}\n", rows.join("\n")))?;
        }
        for from in ["text", "index", "3 parts"] {
            let (mut prepared, mut size) = (0, 0);
            if from == "index" {
                let started = Instant::now();
                prepare_file(&file)?;
                prepared = started.elapsed().as_millis();
                let all = std::fs::read_dir(&folder)?.flatten().filter(|e| e.path().extension().is_some_and(|x| x == "idx"));
                size = all.map(|e| e.metadata().map_or(0, |m| m.len())).sum::<u64>() / 1_000_000;
            }
            if from == "3 parts" {
                // What is rebuilt when one third changed.
                let started = Instant::now();
                prepare_file(&thirds[0])?;
                prepared = started.elapsed().as_millis();
                for third in &thirds[1..] {
                    prepare_file(third)?;
                }
            }
            let before = HELD.load(Relaxed);
            let started = Instant::now();
            let index = match from {
                "index" => open_file(&file)?,
                "text" => Index::open(&std::fs::read_to_string(&file)?)?,
                _ => open_files(&thirds[0], &thirds[1..])?.0,
            };
            let open = started.elapsed().as_micros() as f64 / 1000.0;
            let held = HELD.load(Relaxed).saturating_sub(before) / 1_000_000;
            answers.push(QUERIES.map(|query| index.search(query, None).compact_json()));
            // A long list is asked fewer times: the whole run stays within minutes.
            let rounds = (3_000_000 / text.lines().count()).clamp(3, 200) + 10;
            let mut times = Vec::new();
            for round in 0..rounds {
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
            // The same open list asked by several threads at the same time.
            let started = Instant::now();
            let mut together: Vec<f64> = std::thread::scope(|scope| {
                let askers: Vec<_> = (0..AT_ONCE)
                    .map(|_| {
                        scope.spawn(|| {
                            let mut times = Vec::new();
                            for _ in 10..rounds {
                                for query in QUERIES {
                                    let asked = Instant::now();
                                    std::hint::black_box(index.search(query, None).compact_json());
                                    times.push(asked.elapsed().as_nanos() as f64 / 1000.0);
                                }
                            }
                            times
                        })
                    })
                    .collect();
                askers.into_iter().flat_map(|asker| asker.join().unwrap_or_default()).collect()
            });
            let per_second = together.len() as f64 / started.elapsed().as_secs_f64();
            together.sort_by(f64::total_cmp);
            println!(
                "{}\t{from}\t{prepared}\t{size}\t{open:.1}\t{held}\t{:.1}\t{:.1}\t{:.1}\t{:.1}\t{per_second:.0}\t{}",
                text.lines().count() - 1,
                at(50),
                at(99),
                slowest.0,
                together[(together.len() * 99 / 100).min(together.len() - 1)],
                slowest.1
            );
        }
        assert!(answers.iter().all(|other| *other == answers[0]), "the engines answer differently");
        std::fs::remove_dir_all(&folder)?;
    }
    Ok(())
}
