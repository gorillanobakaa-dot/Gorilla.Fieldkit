//! A list and its prepared index on disk. The index lies beside the list and carries in its name what the list was
//! (size and time of change), so an index of an older list is never opened. It is written whole under another name and
//! then renamed; a search that has the older one open keeps it. Opening a list writes nothing: `prepare_file` does.
use crate::store::{Bytes, Data};
use crate::{prepare, Index, Stamp, MAX_SNAPSHOT};
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::UNIX_EPOCH;

#[cfg(all(any(unix, windows), target_pointer_width = "64"))]
mod map {
    use std::ffi::c_void;
    use std::fs::File;
    use std::io;
    use std::ptr::null_mut;

    #[cfg(unix)]
    extern "C" {
        fn mmap(at: *mut c_void, length: usize, protect: i32, flags: i32, file: i32, offset: i64) -> *mut c_void;
        fn munmap(at: *mut c_void, length: usize) -> i32;
    }

    #[cfg(windows)]
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateFileMappingW(file: *mut c_void, who: *mut c_void, protect: u32, high: u32, low: u32, name: *const u16) -> *mut c_void;
        fn MapViewOfFile(mapping: *mut c_void, access: u32, high: u32, low: u32, length: usize) -> *mut c_void;
        fn UnmapViewOfFile(at: *const c_void) -> i32;
        fn CloseHandle(handle: *mut c_void) -> i32;
    }

    /// A whole file, read-only, as the system gives it page by page.
    pub struct Mapped {
        at: *mut c_void,
        length: usize,
    }

    // SAFETY: the pages are only read, and they live until the value is dropped.
    unsafe impl Send for Mapped {}
    unsafe impl Sync for Mapped {}

    impl Mapped {
        pub fn new(file: &File) -> io::Result<Self> {
            let length = usize::try_from(file.metadata()?.len()).map_err(io::Error::other)?;
            if length == 0 {
                return Err(io::Error::other("empty file"));
            }
            #[cfg(unix)]
            let at = {
                use std::os::fd::AsRawFd;
                const PROT_READ: i32 = 1;
                const MAP_PRIVATE: i32 = 2;
                // SAFETY: a read-only private mapping of an open file, of its own length.
                let at = unsafe { mmap(null_mut(), length, PROT_READ, MAP_PRIVATE, file.as_raw_fd(), 0) };
                if at as isize == -1 {
                    return Err(io::Error::last_os_error());
                }
                at
            };
            #[cfg(windows)]
            let at = {
                use std::os::windows::io::AsRawHandle;
                const PAGE_READONLY: u32 = 2;
                const FILE_MAP_READ: u32 = 4;
                // SAFETY: a read-only mapping of an open file; the view keeps the mapping alive after its handle is closed.
                unsafe {
                    let mapping =
                        CreateFileMappingW(file.as_raw_handle().cast(), null_mut(), PAGE_READONLY, 0, 0, std::ptr::null());
                    if mapping.is_null() {
                        return Err(io::Error::last_os_error());
                    }
                    let at = MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, length);
                    let failed = io::Error::last_os_error();
                    CloseHandle(mapping);
                    if at.is_null() {
                        return Err(failed);
                    }
                    at
                }
            };
            Ok(Mapped { at, length })
        }
    }

    impl crate::store::Bytes for Mapped {
        fn bytes(&self) -> &[u8] {
            // SAFETY: `length` bytes were mapped at `at` and stay mapped while `self` lives. Index files are never
            // written in place, only replaced by renaming.
            unsafe { std::slice::from_raw_parts(self.at.cast(), self.length) }
        }
    }

    impl Drop for Mapped {
        fn drop(&mut self) {
            // SAFETY: exactly what was mapped, once.
            unsafe {
                #[cfg(unix)]
                munmap(self.at, self.length);
                #[cfg(windows)]
                UnmapViewOfFile(self.at);
            }
        }
    }
}

fn whole(path: &Path) -> io::Result<Data> {
    let file = File::open(path)?;
    #[cfg(all(any(unix, windows), target_pointer_width = "64"))]
    let data: Data = Arc::new(map::Mapped::new(&file)?);
    #[cfg(not(all(any(unix, windows), target_pointer_width = "64")))]
    let data: Data = {
        let mut bytes = Vec::new();
        (&file).read_to_end(&mut bytes)?;
        Arc::new(crate::Owned::new(&bytes))
    };
    let _: &dyn Bytes = data.as_ref();
    Ok(data)
}

fn stamp(list: &Path) -> io::Result<Stamp> {
    let about = fs::metadata(list)?;
    let changed = about.modified()?.duration_since(UNIX_EPOCH).map_or(0, |since| since.as_nanos() as u64);
    Ok((about.len(), changed))
}

fn beside(list: &Path, stamp: Stamp) -> PathBuf {
    let name = list.file_name().unwrap_or_default().to_string_lossy();
    list.with_file_name(format!("{name}.{:x}-{:x}.idx", stamp.0, stamp.1))
}

fn read_text(list: &Path) -> Result<String, String> {
    let file = File::open(list).map_err(|err| format!("Could not open the local search list: {err}"))?;
    let mut text = String::new();
    file.take(MAX_SNAPSHOT as u64 + 1)
        .read_to_string(&mut text)
        .map_err(|err| format!("Could not read the local search list: {err}"))?;
    Ok(text)
}

fn ready(list: &Path, stamp: Stamp) -> Option<Index> {
    Index::open_prepared(whole(&beside(list, stamp)).ok()?, stamp).ok()
}

/// Open a list: from its prepared index when there is a good one, from its text otherwise.
pub fn open_file(list: &Path) -> Result<Index, String> {
    match stamp(list).ok().and_then(|stamp| ready(list, stamp)) {
        Some(index) => Ok(index),
        None => Index::open(&read_text(list)?),
    }
}

/// Open a list with the parts or layers the caller may see (`Index::join`). Only these files are read. The first
/// must open; another one that cannot be read, or repeats a thing, is left out and named.
pub fn open_files(first: &Path, more: &[PathBuf]) -> Result<(Index, Vec<PathBuf>), String> {
    let mut parts = vec![open_file(first)?];
    let (mut opened, mut left) = (Vec::new(), Vec::new());
    for path in more {
        match open_file(path) {
            Ok(part) => {
                parts.push(part);
                opened.push(path);
            }
            Err(_) => left.push(path.clone()),
        }
    }
    let (index, refused) = Index::join(parts);
    left.extend(refused.iter().filter_map(|place| place.checked_sub(1)).map(|at| opened[at].clone()));
    Ok((index.expect("the first is never refused"), left))
}

/// Write the prepared index of a list, unless a good one is there. Says whether it wrote one.
pub fn prepare_file(list: &Path) -> Result<bool, String> {
    let before = stamp(list).map_err(|err| format!("Could not open the local search list: {err}"))?;
    if ready(list, before).is_some() {
        return Ok(false);
    }
    let image = prepare(&read_text(list)?, before)?;
    let target = beside(list, before);
    let new = target.with_extension(format!("new-{}", std::process::id()));
    let written = File::create(&new)
        .and_then(|mut file| file.write_all(&image).and_then(|()| file.sync_all()))
        .and_then(|()| fs::rename(&new, &target));
    if let Err(err) = written {
        let _ = fs::remove_file(&new);
        return Err(format!("Could not write the prepared index: {err}"));
    }
    // The indexes of older versions of this list. One that is still open stays until the next time.
    let name = format!("{}.", list.file_name().unwrap_or_default().to_string_lossy());
    for entry in list.parent().and_then(|folder| fs::read_dir(folder).ok()).into_iter().flatten().flatten() {
        let other = entry.file_name().to_string_lossy().into_owned();
        if other.starts_with(&name) && other.ends_with(".idx") && Some(entry.file_name().as_os_str()) != target.file_name() {
            let _ = fs::remove_file(entry.path());
        }
    }
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIST: &str = "FIELDKIT-FIND\t1\ntool:fan\ttool\tfan\tTry the fan\tfan\tx\n";

    fn indexes(folder: &Path) -> Vec<PathBuf> {
        let found = fs::read_dir(folder).unwrap().flatten().map(|entry| entry.path());
        found.filter(|path| path.extension().is_some_and(|e| e == "idx")).collect()
    }

    #[test]
    fn the_index_follows_the_list_and_a_damaged_one_is_not_used() {
        let folder = std::env::temp_dir().join(format!("fieldkit-find-test-{}", std::process::id()));
        fs::create_dir_all(&folder).unwrap();
        let list = folder.join("list.tsv");
        fs::write(&list, LIST).unwrap();
        // A refresh that stopped half way left a file under the other name: it is never opened.
        fs::write(folder.join("list.tsv.1-1.new-1"), b"half").unwrap();
        assert!(open_file(&list).unwrap().get("tool:fan").is_some());
        assert!(indexes(&folder).is_empty(), "opening writes nothing");
        assert_eq!((prepare_file(&list), prepare_file(&list)), (Ok(true), Ok(false)));
        let first = indexes(&folder);
        let open = open_file(&list).unwrap();

        fs::write(&list, format!("{LIST}tool:size\ttool\tsize\tFolders\tdisk\tx\n")).unwrap();
        assert!(open_file(&list).unwrap().get("tool:size").is_some(), "the older index is not used");
        assert_eq!(prepare_file(&list), Ok(true));
        // A search that was open during the replacement goes on with what it had.
        assert!(open.search("fan", None).hits.len() == 1 && open.get("tool:size").is_none());
        drop(open);

        let second: Vec<_> = indexes(&folder).into_iter().filter(|path| !first.contains(path)).collect();
        assert_eq!(second.len(), 1);
        fs::write(&second[0], b"damaged").unwrap();
        assert!(open_file(&list).unwrap().get("tool:size").is_some());
        assert_eq!(prepare_file(&list), Ok(true));
        let _ = fs::remove_dir_all(&folder);
    }

    #[test]
    fn a_changed_part_rebuilds_only_its_own_index() {
        let folder = std::env::temp_dir().join(format!("fieldkit-find-parts-{}", std::process::id()));
        fs::create_dir_all(&folder).unwrap();
        let (one, two) = (folder.join("one.tsv"), folder.join("two.tsv"));
        fs::write(&one, LIST).unwrap();
        fs::write(&two, "FIELDKIT-FIND\t1\ntool:size\ttool\tsize\tFolders\tdisk\tx\n").unwrap();
        assert_eq!((prepare_file(&one), prepare_file(&two)), (Ok(true), Ok(true)));
        let more = [two.clone()];
        let (open, left) = open_files(&one, &more).unwrap();
        assert!(left.is_empty() && open.get("tool:size").is_some());

        fs::write(&two, "FIELDKIT-FIND\t1\ntool:heat\ttool\theat\tDegrees\thot\tx\n").unwrap();
        assert_eq!((prepare_file(&one), prepare_file(&two)), (Ok(false), Ok(true)));
        let (after, _) = open_files(&one, &more).unwrap();
        assert!(after.get("tool:heat").is_some() && after.get("tool:size").is_none());
        assert!(open.get("tool:size").is_some(), "a search that was open keeps what it had");
        drop((open, after));

        // A damaged index of one part: its text is read. A damaged part: the others still answer, and it is named.
        for index in indexes(&folder) {
            fs::write(index, b"damaged").unwrap();
        }
        assert!(open_files(&one, &more).unwrap().0.get("tool:heat").is_some());
        fs::write(&two, "not a list").unwrap();
        let (open, left) = open_files(&one, &more).unwrap();
        assert!(open.get("tool:fan").is_some() && open.get("tool:heat").is_none());
        assert_eq!(left, [two]);
        drop(open);
        let _ = fs::remove_dir_all(&folder);
    }
}
