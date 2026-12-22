//! Read-only SQLite reader, std only: table B-trees, overflow pages, and the -wal file overlaid (committed
//! frames only), so a database an app has open is read as the app sees it. Never writes.

//! Pages are read from disk one at a time, so a 1 GB database costs no more memory than a small one.

use std::cell::RefCell;
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::Path;

#[derive(Debug, Clone)]
pub enum Val {
    Null,
    Int(i64),
    Real(f64),
    Text(String),
    Blob(Vec<u8>),
}

impl Val {
    pub fn text(&self) -> String {
        match self {
            Val::Null => String::new(),
            Val::Int(i) => i.to_string(),
            Val::Real(f) => f.to_string(),
            Val::Text(s) => s.clone(),
            Val::Blob(b) => String::from_utf8_lossy(b).into_owned(),
        }
    }
    pub fn int(&self) -> i64 {
        match self { Val::Int(i) => *i, Val::Real(f) => *f as i64, Val::Text(s) => s.parse().unwrap_or(0), _ => 0 }
    }
    pub fn bytes(&self) -> Vec<u8> {
        match self { Val::Blob(b) => b.clone(), Val::Text(s) => s.as_bytes().to_vec(), _ => vec![] }
    }
}

pub struct Db {
    file: RefCell<File>,
    psize: usize,
    usable: usize,
    wal: Option<RefCell<File>>,
    /// page number -> where its newest committed copy starts in the -wal file
    at: HashMap<u32, u64>,
}

pub struct Table {
    pub name: String,
    pub root: u32,
    pub cols: Vec<String>,
    pub sql: String,
}

fn be(d: &[u8], p: usize, n: usize) -> u64 {
    d.get(p..p + n).map_or(0, |b| b.iter().fold(0u64, |a, &x| (a << 8) | x as u64))
}

fn varint(d: &[u8], p: usize) -> (u64, usize) {
    let mut v = 0u64;
    for i in 0..9 {
        let Some(&b) = d.get(p + i) else { return (v, i.max(1)) };
        if i == 8 {
            return ((v << 8) | b as u64, 9);
        }
        v = (v << 7) | (b & 0x7f) as u64;
        if b & 0x80 == 0 {
            return (v, i + 1);
        }
    }
    (v, 9)
}

impl Db {
    pub fn open(path: &Path) -> Result<Db, String> {
        let said = |e: std::io::Error| format!("{}: {e}", path.display());
        let mut file = File::open(path).map_err(said)?;
        let mut head = [0u8; 100];
        if file.read_exact(&mut head).is_err() || !head.starts_with(b"SQLite format 3\0") {
            return Err("not a SQLite 3 database".into());
        }
        let ps = be(&head, 16, 2) as usize;
        let psize = if ps == 1 { 65536 } else { ps };
        if psize < 512 || psize - (head[20] as usize) < 480 { return Err("damaged SQLite header".into()); }
        let usable = psize - head[20] as usize;
        let mut wp = path.as_os_str().to_owned();
        wp.push("-wal");
        let (mut wal, mut at) = (None, HashMap::new());
        if let Ok(w) = File::open(&wp) {
            at = wal_index(&w, psize);
            if !at.is_empty() { wal = Some(RefCell::new(w)); }
        }
        Ok(Db { file: RefCell::new(file), psize, usable, wal, at })
    }

    fn page(&self, n: u32) -> Vec<u8> {
        let mut pg = vec![0; self.psize];
        let (f, st) = match (&self.wal, self.at.get(&n)) {
            (Some(w), Some(&o)) => (w, o),
            _ => (&self.file, (n as u64).saturating_sub(1) * self.psize as u64),
        };
        let mut f = f.borrow_mut();
        if f.seek(SeekFrom::Start(st)).and_then(|_| f.read_exact(&mut pg)).is_err() { pg.clear(); }
        pg
    }

    fn payload(&self, pg: &[u8], p: usize, total: usize) -> Vec<u8> {
        let u = self.usable;
        let x = u - 35;
        let local = if total <= x {
            total
        } else {
            let m = ((u - 12) * 32 / 255) - 23;
            let k = m + (total - m) % (u - 4);
            if k <= x { k } else { m }
        };
        let mut out = pg.get(p..p + local).unwrap_or(&[]).to_vec();
        if local < total {
            let mut next = be(pg, p + local, 4) as u32;
            let mut guard = 0;
            while next != 0 && out.len() < total && guard < 1_000_000 {
                let op = &self.page(next)[..];
                if op.len() < 4 { break; }
                let take = (total - out.len()).min(u - 4);
                out.extend_from_slice(op.get(4..4 + take).unwrap_or(&[]));
                next = be(op, 0, 4) as u32;
                guard += 1;
            }
        }
        out
    }

    /// Every row of a table B-tree, as (rowid, values).
    pub fn rows(&self, root: u32, limit: usize) -> Vec<(i64, Vec<Val>)> {
        let mut out = Vec::new();
        self.each(root, &mut |id, v| { out.push((id, v)); out.len() < limit });
        out
    }

    /// The same rows, one at a time; `f` returns false to stop.
    pub fn each(&self, root: u32, f: &mut dyn FnMut(i64, Vec<Val>) -> bool) {
        let mut stack = vec![root];
        let mut seen = 0usize;
        while let Some(n) = stack.pop() {
            seen += 1;
            if seen > 10_000_000 { break; }
            let pg = &self.page(n)[..];
            let h = if n == 1 { 100 } else { 0 };
            let Some(&kind) = pg.get(h) else { continue };
            let cells = be(pg, h + 3, 2) as usize;
            match kind {
                0x05 => {
                    let ptrs = h + 12;
                    stack.push(be(pg, h + 8, 4) as u32);
                    for i in (0..cells).rev() {
                        let c = be(pg, ptrs + 2 * i, 2) as usize;
                        stack.push(be(pg, c, 4) as u32);
                    }
                }
                0x0d => {
                    let ptrs = h + 8;
                    for i in 0..cells {
                        let c = be(pg, ptrs + 2 * i, 2) as usize;
                        let (plen, a) = varint(pg, c);
                        let (rowid, b) = varint(pg, c + a);
                        let rec = self.payload(pg, c + a + b, plen as usize);
                        if !f(rowid as i64, record(&rec)) { return; }
                    }
                }
                _ => {}
            }
        }
    }

    pub fn tables(&self) -> Vec<Table> {
        self.rows(1, usize::MAX).into_iter().filter_map(|(_, v)| {
            if v.first().map(|x| x.text()) != Some("table".into()) { return None; }
            let sql = v.get(4).map(|x| x.text()).unwrap_or_default();
            Some(Table { name: v.get(1)?.text(), root: v.get(3)?.int() as u32, cols: columns(&sql), sql })
        }).collect()
    }

    pub fn table(&self, name: &str) -> Option<Table> {
        self.tables().into_iter().find(|t| t.name == name)
    }

    /// Rows as column-name maps; an INTEGER PRIMARY KEY column gets the rowid.
    pub fn select(&self, t: &Table, limit: usize) -> Vec<HashMap<String, Val>> {
        let ipk = ipk_col(&t.sql);
        self.rows(t.root, limit).into_iter().map(|(rid, vals)| {
            let mut m = HashMap::new();
            for (i, c) in t.cols.iter().enumerate() {
                let mut v = vals.get(i).cloned().unwrap_or(Val::Null);
                if matches!(v, Val::Null) && ipk.as_deref() == Some(c.as_str()) { v = Val::Int(rid); }
                m.insert(c.clone(), v);
            }
            m.insert("_rowid".into(), Val::Int(rid));
            m
        }).collect()
    }
}

/// Where the newest committed copy of each page stands in a -wal file. Reads frame headers only.
fn wal_index(w: &File, psize: usize) -> HashMap<u32, u64> {
    let mut at = HashMap::new();
    let mut r = BufReader::with_capacity(1 << 16, w);
    let mut h = [0u8; 32];
    if r.read_exact(&mut h).is_err() || (be(&h, 0, 4) & 0xfffffffe) != 0x377f0682 || be(&h, 8, 4) as usize != psize {
        return at;
    }
    let size = w.metadata().map_or(0, |m| m.len());
    let salt = be(&h, 16, 8);
    let (mut pending, mut p) = (Vec::new(), 32u64);
    while p + 24 + psize as u64 <= size {
        let mut f = [0u8; 24];
        if r.read_exact(&mut f).is_err() || be(&f, 8, 8) != salt { break; }
        pending.push((be(&f, 0, 4) as u32, p + 24));
        if be(&f, 4, 4) != 0 { at.extend(pending.drain(..)); }
        p += 24 + psize as u64;
        if r.seek_relative(psize as i64).is_err() { break; }
    }
    at
}

fn record(r: &[u8]) -> Vec<Val> {
    let (hlen, mut p) = varint(r, 0);
    let mut types = Vec::new();
    while p < hlen as usize && p < r.len() {
        let (t, n) = varint(r, p);
        types.push(t);
        p += n;
    }
    let mut d = hlen as usize;
    types.into_iter().map(|t| {
        let sz = match t { 0 | 8 | 9 | 10 | 11 => 0, 1 => 1, 2 => 2, 3 => 3, 4 => 4, 5 => 6, 6 | 7 => 8, n => ((n - 12) / 2) as usize };
        let b = r.get(d..(d + sz).min(r.len())).unwrap_or(&[]);
        d += sz;
        let int = |b: &[u8]| -> i64 {
            if b.is_empty() { return 0; }
            let mut v: i64 = if b[0] & 0x80 != 0 { -1 } else { 0 };
            for &x in b { v = (v << 8) | x as i64; }
            v
        };
        match t {
            0 => Val::Null,
            1..=6 => Val::Int(int(b)),
            7 => Val::Real(f64::from_bits(be(b, 0, 8))),
            8 => Val::Int(0),
            9 => Val::Int(1),
            n if n >= 12 && n % 2 == 0 => Val::Blob(b.to_vec()),
            n if n >= 13 => Val::Text(String::from_utf8_lossy(b).into_owned()),
            _ => Val::Null,
        }
    }).collect()
}

fn defs(sql: &str) -> Vec<String> {
    let (Some(a), Some(b)) = (sql.find('('), sql.rfind(')')) else { return vec![] };
    let body = &sql[a + 1..b];
    let mut out = Vec::new();
    let (mut depth, mut cur) = (0, String::new());
    for c in body.chars() {
        match c {
            '(' => { depth += 1; cur.push(c) }
            ')' => { depth -= 1; cur.push(c) }
            ',' if depth == 0 => { out.push(cur.trim().to_string()); cur.clear() }
            _ => cur.push(c),
        }
    }
    if !cur.trim().is_empty() { out.push(cur.trim().to_string()); }
    out
}

fn first_word(d: &str) -> String {
    let d = d.trim();
    if let Some(q) = d.chars().next().filter(|c| "\"`[".contains(*c)) {
        let end = if q == '[' { ']' } else { q };
        return d[1..].split(end).next().unwrap_or("").to_string();
    }
    d.split_whitespace().next().unwrap_or("").to_string()
}

fn columns(sql: &str) -> Vec<String> {
    defs(sql).iter().filter(|d| {
        let u = d.to_uppercase();
        !["CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "FOREIGN"].iter().any(|k| u.starts_with(k))
    }).map(|d| first_word(d)).collect()
}

pub fn ipk_col(sql: &str) -> Option<String> {
    defs(sql).iter().find(|d| {
        let u = d.to_uppercase();
        u.contains("INTEGER") && u.contains("PRIMARY KEY")
    }).map(|d| first_word(d))
}

/// Printable strings inside a protobuf message (length-delimited fields, recursively). For Antigravity's steps.
pub fn proto_strings(b: &[u8], depth: usize, out: &mut Vec<String>) {
    let mut p = 0;
    while p < b.len() {
        let (key, n) = varint_le(b, p);
        if n == 0 { return; }
        p += n;
        match key & 7 {
            0 => { let (_, n) = varint_le(b, p); if n == 0 { return; } p += n; }
            1 => p += 8,
            5 => p += 4,
            2 => {
                let (len, n) = varint_le(b, p);
                if n == 0 { return; }
                p += n;
                let Some(s) = b.get(p..p + len as usize) else { return };
                p += len as usize;
                let mut sub = Vec::new();
                if depth < 24 && looks_proto(s) {
                    proto_strings(s, depth + 1, &mut sub);
                }
                if !sub.is_empty() {
                    out.extend(sub);
                } else if let Ok(t) = std::str::from_utf8(s) {
                    let t = t.trim();
                    if t.len() >= 2 && t.chars().filter(|c| c.is_control() && !c.is_whitespace()).count() == 0 {
                        out.push(t.to_string());
                    }
                }
            }
            _ => return,
        }
    }
}

fn looks_proto(s: &[u8]) -> bool {
    if s.is_empty() || std::str::from_utf8(s).map_or(false, |t| t.chars().all(|c| !c.is_control() || c.is_whitespace())) {
        return false;
    }
    let mut p = 0;
    while p < s.len() {
        let (k, n) = varint_le(s, p);
        if n == 0 || k >> 3 == 0 { return false; }
        p += n;
        match k & 7 {
            0 => { let (_, n) = varint_le(s, p); if n == 0 { return false; } p += n; }
            1 => p += 8,
            5 => p += 4,
            2 => { let (l, n) = varint_le(s, p); if n == 0 { return false; } p += n + l as usize; }
            _ => return false,
        }
    }
    p == s.len()
}

fn varint_le(b: &[u8], p: usize) -> (u64, usize) {
    let mut v = 0u64;
    for i in 0..10 {
        let Some(&x) = b.get(p + i) else { return (0, 0) };
        v |= ((x & 0x7f) as u64) << (7 * i);
        if x & 0x80 == 0 { return (v, i + 1); }
    }
    (0, 0)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn columns_and_varint() {
        assert_eq!(columns("CREATE TABLE t (id INTEGER PRIMARY KEY, \"name\" TEXT, x, PRIMARY KEY(id))"), vec!["id", "name", "x"]);
        assert_eq!(ipk_col("CREATE TABLE t (id INTEGER PRIMARY KEY, b)").as_deref(), Some("id"));
        assert_eq!(varint(&[0x81, 0x00], 0), (128, 2));
        let mut v = Vec::new();
        proto_strings(&[0x0a, 0x05, b'h', b'e', b'l', b'l', b'o'], 0, &mut v);
        assert_eq!(v, vec!["hello"]);
    }
}
