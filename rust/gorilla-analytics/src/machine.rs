//! What this computer is: cores, memory and AVX2, so the pools are sized to it.

pub struct Machine {
    pub cores: usize,
    pub ram_mb: u64,
    pub avx2: bool,
}

pub fn detect() -> Machine {
    Machine {
        cores: std::thread::available_parallelism().map(|n| n.get()).unwrap_or(1),
        ram_mb: ram_mb(),
        avx2: avx2(),
    }
}

#[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
fn avx2() -> bool {
    std::is_x86_feature_detected!("avx2")
}

#[cfg(not(any(target_arch = "x86", target_arch = "x86_64")))]
fn avx2() -> bool {
    false
}

#[cfg(target_os = "linux")]
fn ram_mb() -> u64 {
    std::fs::read_to_string("/proc/meminfo")
        .ok()
        .and_then(|t| {
            t.lines()
                .find(|l| l.starts_with("MemTotal:"))
                .and_then(|l| l.split_whitespace().nth(1).and_then(|n| n.parse::<u64>().ok()))
        })
        .map(|kb| kb / 1024)
        .unwrap_or(0)
}

#[cfg(windows)]
fn ram_mb() -> u64 {
    #[repr(C)]
    struct MemoryStatusEx {
        length: u32,
        load: u32,
        total_phys: u64,
        avail_phys: u64,
        total_page: u64,
        avail_page: u64,
        total_virtual: u64,
        avail_virtual: u64,
        avail_ext: u64,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn GlobalMemoryStatusEx(buf: *mut MemoryStatusEx) -> i32;
    }
    let mut m = MemoryStatusEx {
        length: std::mem::size_of::<MemoryStatusEx>() as u32,
        load: 0,
        total_phys: 0,
        avail_phys: 0,
        total_page: 0,
        avail_page: 0,
        total_virtual: 0,
        avail_virtual: 0,
        avail_ext: 0,
    };
    // SAFETY: a plain struct of the documented size, owned here, passed by pointer to a read-only Win32 call.
    if unsafe { GlobalMemoryStatusEx(&mut m) } != 0 {
        m.total_phys / (1024 * 1024)
    } else {
        0
    }
}

#[cfg(target_os = "macos")]
fn ram_mb() -> u64 {
    extern "C" {
        fn sysctlbyname(name: *const u8, old: *mut u64, oldlen: *mut usize, new: *const u8, newlen: usize) -> i32;
    }
    let mut v: u64 = 0;
    let mut len = std::mem::size_of::<u64>();
    // SAFETY: a NUL-terminated name and a u64 out buffer of the stated length; read-only query.
    let rc = unsafe { sysctlbyname(b"hw.memsize\0".as_ptr(), &mut v, &mut len, std::ptr::null(), 0) };
    if rc == 0 {
        v / (1024 * 1024)
    } else {
        0
    }
}

#[cfg(not(any(target_os = "linux", windows, target_os = "macos")))]
fn ram_mb() -> u64 {
    0
}

/// Threads for `jobs` records: every core, but never more threads than batches of 32 records.
pub fn threads_for(m: &Machine, jobs: usize) -> usize {
    m.cores.max(1).min((jobs / 32).max(1))
}

/// Records read per batch: about an eighth of memory at the 64 KiB a record may take, between 1,000 and 200,000.
pub fn batch_for(m: &Machine) -> usize {
    let mb = if m.ram_mb == 0 { 2048 } else { m.ram_mb };
    ((mb as usize * 1024 / 8) / 64).clamp(1000, 200_000)
}
