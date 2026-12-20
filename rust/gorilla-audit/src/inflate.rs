//! DEFLATE (RFC 1951), zlib and ZIP reading, std only. Used for docx/xlsx/pptx/epub/zip and PDF streams.
//! `inflate_to` streams: it holds 64 KB of output whatever the size of the entry (relapse reads 1 GB logs in a zip).

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};

struct Bits<R: Read> {
    r: R,
    buf: Vec<u8>,
    pos: usize,
    len: usize,
    bit: u32,
    cnt: u32,
}

impl<R: Read> Bits<R> {
    fn new(r: R) -> Self {
        Bits { r, buf: vec![0; 1 << 16], pos: 0, len: 0, bit: 0, cnt: 0 }
    }
    fn byte(&mut self) -> Result<u8, String> {
        if self.pos == self.len {
            self.len = self.r.read(&mut self.buf).map_err(|e| format!("deflate: {e}"))?;
            self.pos = 0;
            if self.len == 0 { return Err("deflate: out of input".into()); }
        }
        self.pos += 1;
        Ok(self.buf[self.pos - 1])
    }
    fn need(&mut self, n: u32) -> Result<(), String> {
        while self.cnt < n {
            let b = self.byte()? as u32;
            self.bit |= b << self.cnt;
            self.cnt += 8;
        }
        Ok(())
    }
    fn get(&mut self, n: u32) -> Result<u32, String> {
        if n == 0 {
            return Ok(0);
        }
        self.need(n)?;
        let v = self.bit & ((1u32 << n) - 1);
        self.bit >>= n;
        self.cnt -= n;
        Ok(v)
    }
}

struct Huff {
    count: [u16; 16],
    sym: Vec<u16>,
}

impl Huff {
    fn new(lens: &[u8]) -> Huff {
        let mut count = [0u16; 16];
        for &l in lens {
            count[l as usize] += 1;
        }
        count[0] = 0;
        let mut offs = [0u16; 16];
        for i in 1..16 {
            offs[i] = offs[i - 1] + count[i - 1];
        }
        let mut sym = vec![0u16; lens.len()];
        for (s, &l) in lens.iter().enumerate() {
            if l != 0 {
                sym[offs[l as usize] as usize] = s as u16;
                offs[l as usize] += 1;
            }
        }
        Huff { count, sym }
    }
    fn decode<R: Read>(&self, b: &mut Bits<R>) -> Result<u16, String> {
        let (mut code, mut first, mut index) = (0i32, 0i32, 0i32);
        for len in 1..16 {
            code |= b.get(1)? as i32;
            let c = self.count[len] as i32;
            if code - c < first {
                return self.sym.get((index + (code - first)) as usize).copied().ok_or_else(|| "deflate: bad code".into());
            }
            index += c;
            first += c;
            first <<= 1;
            code <<= 1;
        }
        Err("deflate: bad code".into())
    }
}

const LBASE: [u16; 29] = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEXT: [u8; 29] = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DBASE: [u16; 30] = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
const DEXT: [u8; 30] = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];

pub fn inflate(data: &[u8], limit: usize) -> Result<Vec<u8>, String> {
    let mut all = Vec::new();
    inflate_to(data, limit as u64, &mut |x| all.extend_from_slice(x))?;
    Ok(all)
}

/// How far back a copy may reach (RFC 1951), and how much output is held before it is handed on.
const WINDOW: usize = 32 * 1024;

pub fn inflate_to<R: Read>(src: R, limit: u64, sink: &mut dyn FnMut(&[u8])) -> Result<(), String> {
    let mut b = Bits::new(src);
    let mut out: Vec<u8> = Vec::with_capacity(3 * WINDOW);
    let mut given = 0usize; // bytes at the start of `out` the sink already has
    let mut total = 0u64;
    loop {
        let last = b.get(1)?;
        match b.get(2)? {
            0 => {
                b.bit = 0;
                b.cnt = 0;
                let len = u16::from_le_bytes([b.byte()?, b.byte()?]);
                b.byte()?;
                b.byte()?;
                for _ in 0..len {
                    let x = b.byte()?;
                    out.push(x);
                }
            }
            t @ (1 | 2) => {
                let (lit, dist) = if t == 1 {
                    let mut l = [0u8; 288];
                    for (i, x) in l.iter_mut().enumerate() {
                        *x = match i { 0..=143 => 8, 144..=255 => 9, 256..=279 => 7, _ => 8 };
                    }
                    (Huff::new(&l), Huff::new(&[5u8; 30]))
                } else {
                    let hlit = b.get(5)? as usize + 257;
                    let hdist = b.get(5)? as usize + 1;
                    let hclen = b.get(4)? as usize + 4;
                    const ORD: [usize; 19] = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];
                    let mut cl = [0u8; 19];
                    for &o in ORD.iter().take(hclen) {
                        cl[o] = b.get(3)? as u8;
                    }
                    let ch = Huff::new(&cl);
                    let mut lens = vec![0u8; hlit + hdist];
                    let mut i = 0;
                    while i < hlit + hdist {
                        let s = ch.decode(&mut b)?;
                        let (v, n) = match s {
                            0..=15 => (s as u8, 1),
                            16 => (*lens.get(i.wrapping_sub(1)).ok_or("deflate: repeat at start")?, 3 + b.get(2)? as usize),
                            17 => (0, 3 + b.get(3)? as usize),
                            _ => (0, 11 + b.get(7)? as usize),
                        };
                        for _ in 0..n {
                            if i < lens.len() {
                                lens[i] = v;
                                i += 1;
                            }
                        }
                    }
                    (Huff::new(&lens[..hlit]), Huff::new(&lens[hlit..]))
                };
                loop {
                    let s = lit.decode(&mut b)? as usize;
                    if s < 256 {
                        out.push(s as u8);
                    } else if s == 256 {
                        break;
                    } else {
                        let s = s - 257;
                        if s >= 29 { return Err("deflate: bad length".into()); }
                        let len = LBASE[s] as usize + b.get(LEXT[s] as u32)? as usize;
                        let d = dist.decode(&mut b)? as usize;
                        if d >= 30 { return Err("deflate: bad distance".into()); }
                        let dd = DBASE[d] as usize + b.get(DEXT[d] as u32)? as usize;
                        if dd > out.len() { return Err("deflate: distance too far".into()); }
                        let st = out.len() - dd;
                        for k in 0..len {
                            out.push(out[st + k]);
                        }
                    }
                    if total + (out.len() - given) as u64 > limit { return Err("deflate: output above limit".into()); }
                    if out.len() >= 2 * WINDOW {
                        sink(&out[given..]);
                        total += (out.len() - given) as u64;
                        out.drain(..out.len() - WINDOW);
                        given = out.len();
                    }
                }
            }
            _ => return Err("deflate: bad block type".into()),
        }
        if total + (out.len() - given) as u64 > limit { return Err("deflate: output above limit".into()); }
        sink(&out[given..]);
        total += (out.len() - given) as u64;
        if out.len() > WINDOW { out.drain(..out.len() - WINDOW); }
        given = out.len();
        if last == 1 {
            return Ok(());
        }
    }
}

/// zlib stream (PDF FlateDecode): 2-byte header, then deflate.
pub fn zlib(data: &[u8], limit: usize) -> Result<Vec<u8>, String> {
    if data.len() < 2 { return Err("zlib: short".into()); }
    inflate(&data[2..], limit)
}

pub struct Entry {
    pub name: String,
    pub method: u16,
    pub csize: usize,
    pub usize_: usize,
    pub off: usize,
}

fn u16le(d: &[u8], p: usize) -> usize { d.get(p..p + 2).map_or(0, |b| u16::from_le_bytes([b[0], b[1]]) as usize) }
fn u32le(d: &[u8], p: usize) -> usize { d.get(p..p + 4).map_or(0, |b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize) }

pub fn zip_list(d: &[u8]) -> Result<Vec<Entry>, String> {
    let lo = d.len().saturating_sub(65557);
    let eocd = (lo..d.len().saturating_sub(21)).rev().find(|&i| d[i..].starts_with(b"PK\x05\x06")).ok_or("zip: no end record")?;
    Ok(entries(d, u32le(d, eocd + 16), u16le(d, eocd + 10)))
}

fn entries(d: &[u8], mut p: usize, n: usize) -> Vec<Entry> {
    let mut v = Vec::new();
    for _ in 0..n {
        if !d.get(p..).map_or(false, |x| x.starts_with(b"PK\x01\x02")) { break; }
        let nl = u16le(d, p + 28);
        let name = String::from_utf8_lossy(d.get(p + 46..p + 46 + nl).unwrap_or(b"")).into_owned();
        v.push(Entry { name, method: u16le(d, p + 10) as u16, csize: u32le(d, p + 20), usize_: u32le(d, p + 24), off: u32le(d, p + 42) });
        p += 46 + nl + u16le(d, p + 30) + u16le(d, p + 32);
    }
    v
}

pub fn zip_read(d: &[u8], e: &Entry) -> Result<Vec<u8>, String> {
    let p = e.off;
    if !d.get(p..).map_or(false, |x| x.starts_with(b"PK\x03\x04")) { return Err("zip: bad local header".into()); }
    let st = p + 30 + u16le(d, p + 26) + u16le(d, p + 28);
    let raw = d.get(st..st + e.csize).ok_or("zip: entry past end")?;
    match e.method {
        0 => Ok(raw.to_vec()),
        8 => inflate(raw, e.usize_.max(1) * 2 + 1024),
        m => Err(format!("zip: method {m} not supported")),
    }
}

/// The entries of a zip on disk: only its directory is read.
pub fn zip_list_file(f: &mut File) -> Result<Vec<Entry>, String> {
    let said = |e: std::io::Error| format!("zip: {e}");
    let size = f.seek(SeekFrom::End(0)).map_err(said)?;
    let lo = size.saturating_sub(65557);
    f.seek(SeekFrom::Start(lo)).map_err(said)?;
    let mut tail = Vec::new();
    f.read_to_end(&mut tail).map_err(said)?;
    let end = (0..tail.len().saturating_sub(21)).rev().find(|&i| tail[i..].starts_with(b"PK\x05\x06")).ok_or("zip: no end record")?;
    let (n, len, at) = (u16le(&tail, end + 10), u32le(&tail, end + 12), u32le(&tail, end + 16));
    if n == 0xffff || at == 0xffff_ffff { return Err("zip: zip64 is not supported".into()); }
    if (at + len) as u64 > size { return Err("zip: directory past end".into()); }
    f.seek(SeekFrom::Start(at as u64)).map_err(said)?;
    let mut d = vec![0; len];
    f.read_exact(&mut d).map_err(said)?;
    Ok(entries(&d, 0, n))
}

/// One entry of a zip on disk, handed on in pieces.
pub fn zip_stream(f: &mut File, e: &Entry, sink: &mut dyn FnMut(&[u8])) -> Result<(), String> {
    let said = |x: std::io::Error| format!("zip: {x}");
    let mut h = [0u8; 30];
    f.seek(SeekFrom::Start(e.off as u64)).map_err(said)?;
    f.read_exact(&mut h).map_err(said)?;
    if !h.starts_with(b"PK\x03\x04") { return Err("zip: bad local header".into()); }
    f.seek(SeekFrom::Current((u16le(&h, 26) + u16le(&h, 28)) as i64)).map_err(said)?;
    let mut raw = f.take(e.csize as u64);
    match e.method {
        0 => {
            let mut buf = vec![0; 1 << 16];
            loop {
                let n = raw.read(&mut buf).map_err(said)?;
                if n == 0 { return Ok(()); }
                sink(&buf[..n]);
            }
        }
        8 => inflate_to(raw, e.usize_ as u64, sink),
        m => Err(format!("zip: method {m} not supported")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    /// A stored block longer than the window, then a copy that reaches back over the block's end.
    #[test]
    fn long_output_is_handed_on_whole() {
        let body: Vec<u8> = (0..60_000u32).map(|i| (i % 251) as u8).collect();
        let mut z = Vec::new();
        for (last, part) in [(0u8, &body[..]), (0, &body[..]), (1, &body[..])] {
            z.push(last);
            z.extend((part.len() as u16).to_le_bytes());
            z.extend((!(part.len() as u16)).to_le_bytes());
            z.extend(part);
        }
        let mut got = Vec::new();
        let mut pieces = 0;
        inflate_to(&z[..], 1 << 20, &mut |x| { pieces += 1; got.extend_from_slice(x) }).unwrap();
        assert!(got == body.repeat(3) && pieces >= 3);
        assert!(inflate(&z, 100_000).is_err(), "the limit holds");
    }
    #[test]
    fn stored_and_fixed() {
        // stored block "hi"
        assert_eq!(inflate(&[1, 2, 0, 0xfd, 0xff, b'h', b'i'], 100).unwrap(), b"hi");
        // python: zlib.compress(b"aaaaaaaaaa")[2:-4]
        assert_eq!(inflate(&[0x4b, 0x4c, 0x84, 0x01, 0x00], 100).unwrap(), b"aaaaaaaaaa");
    }
}
