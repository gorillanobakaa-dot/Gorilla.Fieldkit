# Engineering: what clean code and pruning mean here

> The short form reaches every model by itself: `fk dont code` (the rules, each with what it cost here), shown
> before the first edit of a file under `fieldkit/`, `rust/` or `hooks/`, and added to every job brief that names
> one. This page is the long form: the owner's directive of 2026-12-23, checked against this code and this CI.

## 1. Why

Fieldkit and every harness under it (GitHub, Firefox, OpenCode, kernel, their workflows, loops and hooks) must
carry 1,000 merges a day on a 2010 laptop: a processor below an i5 with 2 slow cores, 4 GB of DDR2 or DDR3 memory,
old PCIe lanes, a 5400 rpm disk, no AVX2, no network, all at once. Every program, hook and loop is calculated for
that laptop before it is written, never for the computer it is written on. Every wasted
megabyte, dependency, layer and CI minute is paid on that laptop or in that queue.

**Before anything new is designed** (a program, tool, loop, hook or a whole harness): `fk dont design`. It holds every
cause of high memory and processor use found here, as questions in four groups, each with its rule and what to do
instead. The shared cookbook step `github/design` puts it into the procedures of every project, a new project starts
with it, and a job order that says "new program" carries it. A cause found later is added there the same day.

What holds merges back, in this order (measured 2026-12-23):

1. **CI machine-minutes.** One merge costs 148 machine-minutes; one run of a small pull request costs 36 to 39.
   Four runs are paid per merge. A red run, a second run and a doubled test cost more than any slow function.
2. **Memory and start-up** on the user's laptop (4 GB promise; a hook runs on every command).
3. **Run-time milliseconds** in a hot loop. Real, but third.

## 2. The definition

**Clean code** is the fewest parts that do the job, each one direct, bounded and fast.
**Pruning** is reading code to find and remove:

- logic errors and paths nothing reaches;
- layers, indirection and "maybe later" structure;
- thousands of lines, call chains or a heavy library where a few lines do it;
- wasted time, CPU and memory.

It is **not** deleting lines to make a number fall. Longer code stays when it is faster, uses less memory or
behaves the same every time. A prune that cannot show its number did not happen.

## 3. Rules for every language

The measured rules have one source, `fieldkit/method/dont.yaml` (area `code`); they are not repeated here in other
words. Read them with `fk dont code`. By name:

| Rule id | In five words |
|---------|---------------|
| `code.measure-before-and-after` | a number before and after |
| `code.every-change-says-its-lines` | added, removed, net; 300 budget |
| `code.no-layer-for-one-user` | no abstraction, no single-use helper |
| `code.standard-library-first` | no dependency under 50 lines |
| `code.memory-has-a-stated-bound` | stream or cap, never whole |
| `code.switched-off-code-leaves` | off means removed; rewrite deletes |
| `code.every-program-fits-the-old-laptop` | calculate for 4 GB first |
| `code.a-new-design-starts-from-the-list` | `fk dont design` before line one |
| `code.a-function-fits-one-head` | 10 branches, judged by diff |
| `code.tests-are-code-too` | no doubled or dead tests |
| `code.a-gate-counts-it-does-not-time` | exact counts, never a timing |
| `code.the-second-pass-is-part-of-the-job` | write, then prune, then push |

One rule of the directive has no measured case here yet, so it lives on this page until it has one:
**validate once, at the door.** Check input where it enters the program; inside, trust it. No repeated null
checks, type conversions or re-serialization between internal functions.

## 4. Per language

### Rust
- Borrow by default: `&str`, `&[T]`, `&Path` in parameters; own only where the value must outlive the call.
- No `.clone()`, `Box`, `Arc<Mutex<T>>` or intermediate `.collect()` unless ownership or a thread boundary needs
  it. `Vec::with_capacity` when the size is known. Reuse one buffer in a loop (`buf.clear()`).
- Iterators that fuse; no `dyn Trait` in a hot loop; `write!` into one buffer instead of building `String`s.
- Dependencies: none if std can. If one must come: `default-features = false`, features named one by one.
- Old processors: never `-C target-cpu=native`; the baseline is plain x86-64 (two household laptops have no
  AVX2). Release profile: `opt-level = "s"` or `3` by measurement, `lto = true`, `codegen-units = 1`,
  `panic = "abort"`, `strip = true`. No compile at run time (`fk compileonce`); builds only through `fieldkit emerge`.
- Porting Python to Rust: `fk dont port` (measure first, one tool per change, same table, parity then delete).

### Python
- Generators and `itertools` instead of intermediate lists; `__slots__` (or a tuple) for objects made by the
  thousand; read files line by line or from the end.
- Bulk work goes to built-ins and C-backed modules (`str` methods, `re` compiled once, `hashlib`, `json`,
  `sqlite3`, `mmap`), not to a Python loop over bytes.
- A heavy import used on one cold path is imported inside that path. Then a test patches the name **in the module
  it lives in** (`ci.a-test-patches-a-name-where-it-lives`): a lazy import is not an attribute of the importer.
- Flat control flow: early returns, no `try` inside `try`, no class where a function and a dict do.
- One process, not one per file (`fieldkit many`); a process start costs more than most functions on Windows.

### Shell and PowerShell
- One program for many files, never a loop that starts a program per file. No `cat FILE | grep`; no pipeline of
  five tools where one `awk` or one Python call does it. Quote every variable. Multi-line scripts live in files.
- PowerShell for owner commands only: one copyable block, full paths.

### YAML and other data
- Data before code: a table in YAML read once, not the same list typed in two programs.
- One reader per table, one generator per generated file; never edit a generated file by hand.
- A quoted multi-line scalar folds its line breaks into spaces: a proof row written that way matches nothing.

### GitHub Actions
- A job runs only when its paths changed; a newer push cancels the older run; a proven tree is not tested again.
- No install from the network inside a job when the runner image already has the tool (clippy, rustfmt).
- Every new step states its machine-minutes per run, measured, in the pull request that adds it.

### JavaScript and TypeScript (OpenCode), C and C++ (Firefox, kernel)
- The same rules. No new npm package for a ten-line function; no framework layer over the platform API.
- C and C++: sizes and lengths travel with their buffers; no allocation in a loop that can reuse; follow the
  upstream project's own style and lints, since our patches must rebase onto it.

## 5. Two passes, always

1. **Pass 1:** the direct working code.
2. **Pass 2, before the push:** read your own diff against `fk dont code`. Fold single-use layers, drop copies and
   unused imports, delete what the change made dead, ask whether a shorter way exists. State the lines and the
   number. Then the gates.

The mechanical half of pass 2 is a gate (section 6). A model pass costs money per pull request, so it is paid
only for a change over its line budget, not for all 1,000 a day.

## 6. The gates (what refuses, not what is hoped for)

A gate here must run offline, on Windows and Linux, in seconds, and give the same answer twice.

| Gate | What it refuses | How | State |
|------|-----------------|-----|-------|
| Diff gate, Python | a new or changed function over 10 branches; an unused import or name in a touched file; a pull request with no line count | standard library `ast`, only what the change touches, in `ship preflight` and CI | plan row G18.87 |
| Rust lints | performance and needless-allocation lints, any warning | `[lints.clippy]` in each crate, `cargo clippy --offline --locked -- -D warnings` in the job that already builds it | plan row G18.88 |
| Counted limits | peak memory over the stated cap of a command; binary size over its cap | counted on the CI runner, same input every time | plan row G18.88 |
| Dependency gate | a new name in `Cargo.toml`, `pyproject.toml` or a requirements file without its card | text check of the changed file against the list of known names | plan row G18.89 |

The Python diff gate is there to stop convoluted new code where a short one does the job. A proven tool moved in
whole is not rewritten to pass it: the owner lists its folder in `fieldkit/method/codegate_proven.yaml` with four
facts (is it clean, is it sane, does it work, was a simpler way tried). Its files arrive as they were built and may
not grow afterwards. Shortening is not a goal (owner 2026-12-26): code that works, behaves and can be run by a
model stays as long as it needs. A function there is changed only when a fault or a new need touches it, and
then the change is compared before and after (plan row G19.204).

Lint names for the Rust table. In the `perf` group (deny the group): `box_collection`, `vec_init_then_push`,
`large_enum_variant`. Pedantic, switched on by name: `inefficient_to_string`, `large_types_passed_by_value`,
`trivially_copy_pass_by_ref`, `unnecessary_wraps`. Nursery, which can be wrong, so each gets an `allow` with a
one-line reason where it misfires: `redundant_clone`, `needless_collect`, `cognitive_complexity`.
(Groups read from the installed clippy on 2026-12-23 with `clippy-driver -W help`; read them again when it updates.)

## 7. What changed from the directive as written, and why

The idea is kept everywhere. Five lines would have hurt the goal as written:

| As written | Problem here, measured | What the harness does instead |
|------------|------------------------|-------------------------------|
| `ruff check .` with complexity 10 on the whole repository | 3,021 functions fail on day one: every push refused | the limit judges only what a change touches; old code falls by trim rows |
| benchmark gate, mean within 5 % | shared CI machines vary by more; a red by chance already closes a whole batch | gate on exact counts and caps; timings are reported before and after |
| a pull request over 300 lines needs an `architecture-approved` label | a label is a person in the loop; the harness runs unattended for months | over 300 net lines the change names what it removes, or is split by the harness |
| a maintainer approves every change to a dependency file | the same, once per pull request | a new outside party is one yes/no for the owner, once; known names pass |
| `cargo +nightly udeps`, `cargo deny`, `cargo bloat`, `memray`, `deptry`, `pytest-benchmark` | need the network or a nightly compiler; memray has no Windows build; each is a new dependency of the gate itself | clippy (already in the toolchain, offline) and small standard-library checks |
| a model audit pass on every pull request | 1,000 model runs a day | the mechanical gate is free; a model pass only over the line budget |

The original text, word for word, is kept by the owner outside this repository.
