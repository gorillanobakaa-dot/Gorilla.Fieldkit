//! The two process facts the hook server wants and std does not give: the parent's id (the session a hook belongs to
//! is found from it) and 16 fresh bytes for the nonce.

#[cfg(windows)]
pub fn ppid() -> u32 {
    #[repr(C)]
    struct ProcessEntry32W {
        size: u32,
        usage: u32,
        pid: u32,
        heap: usize,
        module: u32,
        threads: u32,
        parent: u32,
        pri: i32,
        flags: u32,
        exe: [u16; 260],
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateToolhelp32Snapshot(flags: u32, pid: u32) -> isize;
        fn Process32FirstW(h: isize, e: *mut ProcessEntry32W) -> i32;
        fn Process32NextW(h: isize, e: *mut ProcessEntry32W) -> i32;
        fn CloseHandle(h: isize) -> i32;
    }
    let me = std::process::id();
    let mut found = 0;
    // SAFETY: plain Win32 calls on a snapshot handle this function opens and closes; the entry is initialised with its size.
    unsafe {
        let snap = CreateToolhelp32Snapshot(2, 0);
        if snap == -1 {
            return 0;
        }
        let mut e = ProcessEntry32W {
            size: std::mem::size_of::<ProcessEntry32W>() as u32,
            usage: 0,
            pid: 0,
            heap: 0,
            module: 0,
            threads: 0,
            parent: 0,
            pri: 0,
            flags: 0,
            exe: [0; 260],
        };
        let mut ok = Process32FirstW(snap, &mut e);
        while ok != 0 {
            if e.pid == me {
                found = e.parent;
                break;
            }
            ok = Process32NextW(snap, &mut e);
        }
        CloseHandle(snap);
    }
    found
}

#[cfg(not(windows))]
pub fn ppid() -> u32 {
    extern "C" {
        fn getppid() -> i32;
    }
    // SAFETY: getppid has no arguments and cannot fail.
    unsafe { getppid() as u32 }
}

/// 16 bytes from the keys std seeds its hash maps with (the operating system's random source).
pub fn random16() -> [u8; 16] {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};
    let mut out = [0u8; 16];
    for (i, part) in out.chunks_mut(8).enumerate() {
        let mut h = RandomState::new().build_hasher();
        h.write_u64(i as u64 ^ std::process::id() as u64);
        part.copy_from_slice(&h.finish().to_le_bytes());
    }
    out
}
