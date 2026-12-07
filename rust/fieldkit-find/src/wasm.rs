//! The same search for a program that is not written in Rust: one WebAssembly module with no imports, so it can reach
//! neither files nor the network. Gorilla OpenCode carries it. One caller at a time; text is UTF-8.
use crate::Index;
use std::cell::RefCell;

thread_local! {
    static INDEX: RefCell<Option<Index>> = const { RefCell::new(None) };
    static INPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static OUTPUT: RefCell<String> = const { RefCell::new(String::new()) };
}

fn input() -> String {
    INPUT.with_borrow(|bytes| String::from_utf8_lossy(bytes).into_owned())
}

fn answer(text: String) -> u64 {
    OUTPUT.with_borrow_mut(|out| {
        *out = text;
        (out.as_ptr() as u64) << 32 | out.len() as u64
    })
}

/// Where to write `size` bytes of text before the next call.
#[no_mangle]
pub extern "C" fn fieldkit_find_input(size: usize) -> *mut u8 {
    INPUT.with_borrow_mut(|bytes| {
        *bytes = vec![0; size];
        bytes.as_mut_ptr()
    })
}

/// Read the list in the input. The answer is empty, or why the list was refused. Address in the high half, size in the low.
#[no_mangle]
pub extern "C" fn fieldkit_find_open() -> u64 {
    match Index::open(&input()) {
        Ok(index) => {
            INDEX.set(Some(index));
            answer(String::new())
        }
        Err(why) => answer(why),
    }
}

/// The IDs that fit the message in the input (`Index::offer`), best first, one per line.
#[no_mangle]
pub extern "C" fn fieldkit_find_offer() -> u64 {
    let message = input();
    INDEX.with_borrow(|index| {
        let hits = index.as_ref().map_or(Vec::new(), |index| index.offer(&message));
        answer(hits.iter().map(|r| r.id.as_str()).collect::<Vec<_>>().join("\n"))
    })
}
