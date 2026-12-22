//! A zstd decoder, std only (RFC 8878): frames, raw/RLE/compressed blocks, Huffman literals (1 and 4 streams, repeat
//! tables), FSE sequences (predefined, RLE, compressed and repeat tables). It exists so `ga session-cost` can read the
//! Codex desktop app's finished rollouts (.jsonl.zst) with no library. No dictionaries; the content checksum is skipped.
//! The whole output is kept in memory (a session log is a few megabytes); `decompress` refuses more than `LIMIT`.

pub const LIMIT: usize = 1 << 30;

type R<T> = Result<T, String>;

fn err<T>(m: &str) -> R<T> { Err(format!("zstd: {m}")) }

// ---------- bit readers ----------

/// Forward, least-significant bit first (the FSE table description).
struct Fwd<'a> { b: &'a [u8], pos: usize }

impl<'a> Fwd<'a> {
    fn bits(&mut self, n: usize) -> u64 {
        let mut v = 0u64;
        for j in 0..n {
            let p = self.pos + j;
            let bit = self.b.get(p / 8).map_or(0, |x| (x >> (p % 8)) & 1) as u64;
            v |= bit << j;
        }
        self.pos += n;
        v
    }
    fn bytes_used(&self) -> usize { self.pos.div_ceil(8) }
}

/// Backward: the last byte holds a 1 marker above the data; bits are read from the top down.
struct Back<'a> { b: &'a [u8], pos: i64 }

impl<'a> Back<'a> {
    fn new(b: &'a [u8]) -> R<Back<'a>> {
        let Some(&last) = b.last() else { return err("empty bit stream") };
        if last == 0 { return err("bit stream without its end marker"); }
        Ok(Back { b, pos: 8 * (b.len() as i64 - 1) + (7 - last.leading_zeros() as i64) })
    }
    fn bit(&self, p: i64) -> u64 { if p < 0 { 0 } else { self.b.get((p / 8) as usize).map_or(0, |x| ((x >> (p % 8)) & 1) as u64) } }
    /// The next `n` bits without taking them (zeros past the start).
    fn peek(&self, n: usize) -> u64 {
        let mut v = 0u64;
        for j in 0..n as i64 { v |= self.bit(self.pos - n as i64 + j) << j; }
        v
    }
    fn take(&mut self, n: usize) -> u64 { let v = self.peek(n); self.pos -= n as i64; v }
}

// ---------- FSE ----------

#[derive(Clone, Copy, Default)]
struct Cell { sym: u16, nb: u8, base: u32 }

#[derive(Clone, Default)]
struct Fse { al: usize, t: Vec<Cell> }

fn highbit(x: u32) -> u32 { 31 - x.leading_zeros() }

fn build(counts: &[i32], al: usize) -> R<Fse> {
    let size = 1usize << al;
    let mut t = vec![Cell::default(); size];
    let mut high = size;
    for (s, &c) in counts.iter().enumerate() {
        if c == -1 { high -= 1; t[high].sym = s as u16; }
    }
    let (mask, step) = (size - 1, (size >> 1) + (size >> 3) + 3);
    let mut pos = 0usize;
    for (s, &c) in counts.iter().enumerate() {
        for _ in 0..c.max(0) {
            t[pos].sym = s as u16;
            pos = (pos + step) & mask;
            while pos >= high { pos = (pos + step) & mask; }
        }
    }
    if pos != 0 { return err("bad FSE table"); }
    let mut next: Vec<u32> = counts.iter().map(|&c| if c == -1 { 1 } else { c.max(0) as u32 }).collect();
    for cell in t.iter_mut() {
        let n = next[cell.sym as usize];
        next[cell.sym as usize] += 1;
        let nb = al as u32 - highbit(n);
        cell.nb = nb as u8;
        cell.base = (n << nb) - size as u32;
    }
    Ok(Fse { al, t })
}

/// An FSE table description -> (table, bytes used).
fn read_table(b: &[u8], max_al: usize, max_sym: usize) -> R<(Fse, usize)> {
    let mut r = Fwd { b, pos: 0 };
    let al = r.bits(4) as usize + 5;
    if al > max_al { return err("FSE accuracy too large"); }
    let mut remaining = (1i32 << al) + 1;
    let mut threshold = 1i32 << al;
    let mut nb = al + 1;
    let mut counts: Vec<i32> = vec![];
    let mut prev0 = false;
    while remaining > 1 && counts.len() <= max_sym {
        if prev0 {
            loop {
                let n = r.bits(2) as usize;
                for _ in 0..n { counts.push(0); }
                if n != 3 { break; }
                if r.pos / 8 > b.len() { return err("cut FSE table"); }
            }
            prev0 = false;
            if counts.len() > max_sym + 1 { return err("too many symbols"); }
            continue;
        }
        let max = (2 * threshold - 1) - remaining;
        let low = r.bits(nb - 1) as i32;
        let mut count;
        if low < max { count = low; } else {
            let v = low | ((r.bits(1) as i32) << (nb - 1));
            count = if v >= threshold { v - max } else { v };
        }
        count -= 1;
        remaining -= count.abs();
        counts.push(count);
        prev0 = count == 0;
        while remaining < threshold { nb -= 1; threshold >>= 1; }
        if r.pos / 8 > b.len() + 1 { return err("cut FSE table"); }
    }
    if remaining != 1 { return err("bad FSE counts"); }
    let used = r.bytes_used();
    Ok((build(&counts, al)?, used))
}

fn rle_table(sym: u8) -> Fse { Fse { al: 0, t: vec![Cell { sym: sym as u16, nb: 0, base: 0 }] } }

const LL_DEF: [i32; 36] = [4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1, -1, -1, -1, -1];
const ML_DEF: [i32; 53] = [1, 4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1];
const OF_DEF: [i32; 29] = [1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1];
const LL_BASE: [(u32, u32); 36] = [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (7, 0), (8, 0), (9, 0), (10, 0), (11, 0), (12, 0), (13, 0), (14, 0), (15, 0),
    (16, 1), (18, 1), (20, 1), (22, 1), (24, 2), (28, 2), (32, 3), (40, 3), (48, 4), (64, 6), (128, 7), (256, 8), (512, 9), (1024, 10), (2048, 11), (4096, 12),
    (8192, 13), (16384, 14), (32768, 15), (65536, 16)];
const ML_BASE: [(u32, u32); 53] = [(3, 0), (4, 0), (5, 0), (6, 0), (7, 0), (8, 0), (9, 0), (10, 0), (11, 0), (12, 0), (13, 0), (14, 0), (15, 0), (16, 0), (17, 0), (18, 0),
    (19, 0), (20, 0), (21, 0), (22, 0), (23, 0), (24, 0), (25, 0), (26, 0), (27, 0), (28, 0), (29, 0), (30, 0), (31, 0), (32, 0), (33, 0), (34, 0),
    (35, 1), (37, 1), (39, 1), (41, 1), (43, 2), (47, 2), (51, 3), (59, 3), (67, 4), (83, 4), (99, 5), (131, 7), (259, 8), (515, 9), (1027, 10), (2051, 11),
    (4099, 12), (8195, 13), (16387, 14), (32771, 15), (65539, 16)];

// ---------- Huffman ----------

#[derive(Clone, Default)]
struct Huff { bits: usize, t: Vec<(u8, u8)> } // per code of `bits` bits: (symbol, length)

fn huff_from_weights(mut w: Vec<u8>) -> R<Huff> {
    let sum: u32 = w.iter().filter(|x| **x > 0).map(|x| 1u32 << (*x - 1)).sum();
    if sum == 0 { return err("empty Huffman weights"); }
    let bits = 32 - sum.leading_zeros() as usize; // the next power of two above the sum
    let rest = (1u32 << bits) - sum;
    if rest == 0 || !rest.is_power_of_two() { return err("bad Huffman weights"); }
    w.push(rest.trailing_zeros() as u8 + 1);
    if bits > 11 { return err("Huffman table too deep"); }
    let mut start = vec![0usize; bits + 2];
    for l in 1..=bits { start[l + 1] = start[l] + (w.iter().filter(|x| **x as usize == l).count() << (l - 1)); }
    let mut t = vec![(0u8, 0u8); 1 << bits];
    let mut next = start.clone();
    for (s, &x) in w.iter().enumerate() {
        if x == 0 { continue; }
        let n = 1usize << (x - 1);
        let at = next[x as usize];
        for e in &mut t[at..at + n] { *e = (s as u8, (bits + 1 - x as usize) as u8); }
        next[x as usize] += n;
    }
    Ok(Huff { bits, t })
}

fn read_huff(b: &[u8]) -> R<(Huff, usize)> {
    let Some(&h) = b.first() else { return err("cut Huffman table") };
    if h >= 128 {
        let n = h as usize - 127;
        let nb = n.div_ceil(2);
        if b.len() < 1 + nb { return err("cut Huffman weights"); }
        let mut w = vec![];
        for i in 0..n { let x = b[1 + i / 2]; w.push(if i % 2 == 0 { x >> 4 } else { x & 15 }); }
        return Ok((huff_from_weights(w)?, 1 + nb));
    }
    let n = h as usize;
    if b.len() < 1 + n { return err("cut Huffman table"); }
    let (fse, used) = read_table(&b[1..1 + n], 6, 255)?;
    let mut bs = Back::new(&b[1 + used..1 + n])?;
    let (mut s1, mut s2) = (bs.take(fse.al) as usize, bs.take(fse.al) as usize);
    let mut w: Vec<u8> = vec![];
    loop {
        let c = fse.t[s1];
        w.push(c.sym as u8);
        s1 = c.base as usize + bs.take(c.nb as usize) as usize;
        if bs.pos < 0 { w.push(fse.t[s2].sym as u8); break; }
        let c = fse.t[s2];
        w.push(c.sym as u8);
        s2 = c.base as usize + bs.take(c.nb as usize) as usize;
        if bs.pos < 0 { w.push(fse.t[s1].sym as u8); break; }
        if w.len() > 255 { return err("too many Huffman weights"); }
    }
    Ok((huff_from_weights(w)?, 1 + n))
}

fn huff_stream(h: &Huff, b: &[u8], count: usize, out: &mut Vec<u8>) -> R<()> {
    let mut bs = Back::new(b)?;
    for _ in 0..count {
        let (sym, len) = h.t[bs.peek(h.bits) as usize];
        bs.pos -= len as i64;
        if bs.pos < 0 { return err("Huffman stream overrun"); }
        out.push(sym);
    }
    Ok(())
}

// ---------- blocks ----------

#[derive(Default)]
struct State { huff: Option<Huff>, ll: Option<Fse>, of: Option<Fse>, ml: Option<Fse>, rep: [usize; 3] }

fn literals(b: &[u8], st: &mut State) -> R<(Vec<u8>, usize)> {
    if b.is_empty() { return err("cut literals"); }
    let (kind, fmt) = (b[0] & 3, (b[0] >> 2) & 3);
    if kind < 2 {
        let (n, hdr) = match fmt {
            0 | 2 => ((b[0] >> 3) as usize, 1),
            1 => { if b.len() < 2 { return err("cut literals"); } (((b[0] >> 4) as usize) | ((b[1] as usize) << 4), 2) }
            _ => { if b.len() < 3 { return err("cut literals"); } (((b[0] >> 4) as usize) | ((b[1] as usize) << 4) | ((b[2] as usize) << 12), 3) }
        };
        return if kind == 0 {
            if b.len() < hdr + n { return err("cut raw literals"); }
            Ok((b[hdr..hdr + n].to_vec(), hdr + n))
        } else {
            if b.len() < hdr + 1 { return err("cut RLE literals"); }
            Ok((vec![b[hdr]; n], hdr + 1))
        };
    }
    let (hdr, streams, bits) = match fmt { 0 => (3, 1, 10), 1 => (3, 4, 10), 2 => (4, 4, 14), _ => (5, 4, 18) };
    if b.len() < hdr { return err("cut literals"); }
    let mut v = 0u64;
    for (i, x) in b[..hdr].iter().enumerate() { v |= (*x as u64) << (8 * i); }
    let (regen, comp) = (((v >> 4) & ((1 << bits) - 1)) as usize, ((v >> (4 + bits)) & ((1 << bits) - 1)) as usize);
    if b.len() < hdr + comp { return err("cut compressed literals"); }
    let body = &b[hdr..hdr + comp];
    let used = if kind == 2 { let (h, u) = read_huff(body)?; st.huff = Some(h); u } else { 0 };
    let Some(h) = st.huff.clone() else { return err("literals reuse a Huffman table that was never sent") };
    let data = &body[used..];
    let mut out = Vec::with_capacity(regen);
    if streams == 1 { huff_stream(&h, data, regen, &mut out)?; } else {
        if data.len() < 6 { return err("cut jump table"); }
        let s1 = u16::from_le_bytes([data[0], data[1]]) as usize;
        let s2 = u16::from_le_bytes([data[2], data[3]]) as usize;
        let s3 = u16::from_le_bytes([data[4], data[5]]) as usize;
        if 6 + s1 + s2 + s3 > data.len() { return err("bad jump table"); }
        let seg = regen.div_ceil(4);
        let cut = [6, 6 + s1, 6 + s1 + s2, 6 + s1 + s2 + s3, data.len()];
        for i in 0..4 {
            let n = if i < 3 { seg } else { regen.saturating_sub(3 * seg) };
            huff_stream(&h, &data[cut[i]..cut[i + 1]], n, &mut out)?;
        }
    }
    Ok((out, hdr + comp))
}

fn pick(mode: u8, b: &[u8], i: &mut usize, def: &[i32], al: usize, max_al: usize, max_sym: usize, prev: &Option<Fse>) -> R<Fse> {
    Ok(match mode {
        0 => build(def, al)?,
        1 => { let s = *b.get(*i).ok_or("zstd: cut RLE symbol")?; *i += 1; rle_table(s) }
        2 => { let (f, u) = read_table(&b[(*i).min(b.len())..], max_al, max_sym)?; *i += u; f }
        _ => prev.clone().ok_or("zstd: a repeated table that was never sent")?,
    })
}

fn block(b: &[u8], st: &mut State, out: &mut Vec<u8>) -> R<()> {
    let (lit, used) = literals(b, st)?;
    let mut i = used;
    let Some(&c0) = b.get(i) else { return err("cut sequences") };
    i += 1;
    let nseq = if c0 == 0 { 0 } else if c0 < 128 { c0 as usize } else if c0 < 255 {
        let c1 = *b.get(i).ok_or("zstd: cut sequences")? as usize; i += 1; ((c0 as usize - 128) << 8) + c1
    } else {
        if b.len() < i + 2 { return err("cut sequences"); }
        let n = b[i] as usize + ((b[i + 1] as usize) << 8) + 0x7F00; i += 2; n
    };
    if nseq == 0 { out.extend_from_slice(&lit); return Ok(()); }
    let modes = *b.get(i).ok_or("zstd: cut sequences")?;
    i += 1;
    let ll = pick(modes >> 6, b, &mut i, &LL_DEF, 6, 9, 35, &st.ll)?;
    let of = pick((modes >> 4) & 3, b, &mut i, &OF_DEF, 5, 8, 31, &st.of)?;
    let ml = pick((modes >> 2) & 3, b, &mut i, &ML_DEF, 6, 9, 52, &st.ml)?;
    let mut bs = Back::new(&b[i.min(b.len())..])?;
    let (mut sl, mut so, mut sm) = (bs.take(ll.al) as usize, bs.take(of.al) as usize, bs.take(ml.al) as usize);
    let mut lp = 0usize;
    for n in 0..nseq {
        let (cl, co, cm) = (ll.t[sl], of.t[so], ml.t[sm]);
        let ocode = co.sym as usize;
        if ocode > 31 { return err("offset code too large"); }
        let ov = (1u64 << ocode) + bs.take(ocode);
        let (mb, mx) = *ML_BASE.get(cm.sym as usize).ok_or("zstd: bad match length code")?;
        let mlen = mb as usize + bs.take(mx as usize) as usize;
        let (lb, lx) = *LL_BASE.get(cl.sym as usize).ok_or("zstd: bad literal length code")?;
        let llen = lb as usize + bs.take(lx as usize) as usize;
        let off;
        if ov > 3 { off = ov as usize - 3; st.rep = [off, st.rep[0], st.rep[1]]; } else {
            let ix = (ov as usize - 1) + (llen == 0) as usize; // 0..=3
            off = if ix == 3 { st.rep[0].saturating_sub(1) } else { st.rep[ix] };
            if off == 0 { return err("zero offset"); }
            match ix { 0 => {}, 1 => st.rep = [st.rep[1], st.rep[0], st.rep[2]], 2 => st.rep = [st.rep[2], st.rep[0], st.rep[1]], _ => st.rep = [off, st.rep[0], st.rep[1]] }
        }
        if lp + llen > lit.len() { return err("literal length past the literals"); }
        out.extend_from_slice(&lit[lp..lp + llen]);
        lp += llen;
        if off > out.len() { return err("offset before the start of the output"); }
        let from = out.len() - off;
        for k in 0..mlen { let x = out[from + k]; out.push(x); }
        if out.len() > LIMIT { return err("output too large"); }
        if n + 1 < nseq {
            sl = cl.base as usize + bs.take(cl.nb as usize) as usize;
            sm = cm.base as usize + bs.take(cm.nb as usize) as usize;
            so = co.base as usize + bs.take(co.nb as usize) as usize;
            if bs.pos < 0 { return err("sequence stream overrun"); }
        }
    }
    out.extend_from_slice(&lit[lp..]);
    st.ll = Some(ll);
    st.of = Some(of);
    st.ml = Some(ml);
    Ok(())
}

/// Every frame in `b` (skippable frames skipped) -> the decompressed bytes.
pub fn decompress(b: &[u8]) -> R<Vec<u8>> {
    let mut out: Vec<u8> = vec![];
    let mut i = 0usize;
    while i < b.len() {
        if b.len() < i + 4 { return err("cut frame"); }
        let magic = u32::from_le_bytes([b[i], b[i + 1], b[i + 2], b[i + 3]]);
        i += 4;
        if magic & 0xFFFF_FFF0 == 0x184D_2A50 {
            if b.len() < i + 4 { return err("cut skippable frame"); }
            let n = u32::from_le_bytes([b[i], b[i + 1], b[i + 2], b[i + 3]]) as usize;
            i += 4 + n;
            continue;
        }
        if magic != 0xFD2F_B528 { return err("not a zstd frame"); }
        let d = *b.get(i).ok_or("zstd: cut frame header")?;
        i += 1;
        let (fcs, single, check, dict) = (d >> 6, d & 0x20 != 0, d & 4 != 0, d & 3);
        if !single { i += 1; }
        i += [0, 1, 2, 4][dict as usize];
        if dict != 0 { return err("dictionaries are not supported"); }
        i += match fcs { 0 => single as usize, 1 => 2, 2 => 4, _ => 8 };
        let mut st = State { rep: [1, 4, 8], ..Default::default() };
        loop {
            if b.len() < i + 3 { return err("cut block header"); }
            let h = b[i] as usize | (b[i + 1] as usize) << 8 | (b[i + 2] as usize) << 16;
            i += 3;
            let (last, kind, size) = (h & 1 != 0, (h >> 1) & 3, h >> 3);
            match kind {
                0 => { if b.len() < i + size { return err("cut raw block"); } out.extend_from_slice(&b[i..i + size]); i += size; }
                1 => { let x = *b.get(i).ok_or("zstd: cut RLE block")?; out.extend(std::iter::repeat(x).take(size)); i += 1; }
                2 => { if b.len() < i + size { return err("cut block"); } block(&b[i..i + size], &mut st, &mut out)?; i += size; }
                _ => return err("reserved block type"),
            }
            if out.len() > LIMIT { return err("output too large"); }
            if last { break; }
        }
        if check { i += 4; }
    }
    Ok(out)
}
