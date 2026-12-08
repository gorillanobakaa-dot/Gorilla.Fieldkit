//! The small part of Python's `marshal` the hook wire uses: encode (module, stdin bytes, cwd, env, pid, ppid) and decode
//! (exit code, stdout, stderr). Anything else read from the server is an error, and an error means the Python path.

#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    None,
    Int(i64),
    Str(String),
    Tuple(Vec<Value>),
}

fn put_len(out: &mut Vec<u8>, n: usize) {
    out.extend_from_slice(&(n as i32).to_le_bytes());
}

fn put_str(out: &mut Vec<u8>, s: &str) {
    out.push(b'u');
    put_len(out, s.len());
    out.extend_from_slice(s.as_bytes());
}

/// marshal.dumps((module, data, cwd, env, pid, ppid)), loadable by Python's marshal.loads.
pub fn encode_call(module: &str, data: &[u8], cwd: &str, env: &[(String, String)], pid: u32, ppid: u32) -> Vec<u8> {
    let mut out = vec![b'('];
    put_len(&mut out, 6);
    put_str(&mut out, module);
    out.push(b's');
    put_len(&mut out, data.len());
    out.extend_from_slice(data);
    put_str(&mut out, cwd);
    out.push(b'{');
    for (k, v) in env {
        put_str(&mut out, k);
        put_str(&mut out, v);
    }
    out.push(b'0');
    for n in [pid, ppid] {
        out.push(b'i');
        out.extend_from_slice(&(n as i32).to_le_bytes());
    }
    out
}

struct Reader<'a> {
    b: &'a [u8],
    at: usize,
    refs: Vec<Option<Value>>,
}

impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        let end = self.at.checked_add(n).filter(|e| *e <= self.b.len()).ok_or("short marshal")?;
        let s = &self.b[self.at..end];
        self.at = end;
        Ok(s)
    }

    fn i32(&mut self) -> Result<i32, String> {
        let s = self.take(4)?;
        Ok(i32::from_le_bytes([s[0], s[1], s[2], s[3]]))
    }

    fn text(&mut self, n: usize) -> Result<Value, String> {
        Ok(Value::Str(String::from_utf8_lossy(self.take(n)?).into_owned()))
    }

    fn value(&mut self) -> Result<Value, String> {
        let code = self.take(1)?[0];
        let (kind, flagged) = (code & 0x7f, code & 0x80 != 0);
        let slot = if flagged && kind != b'r' {
            self.refs.push(None);
            Some(self.refs.len() - 1)
        } else {
            None
        };
        let v = match kind {
            b'N' => Value::None,
            b'i' => Value::Int(self.i32()? as i64),
            b'z' | b'Z' => {
                let n = self.take(1)?[0] as usize;
                self.text(n)?
            }
            b'a' | b'A' | b'u' | b't' => {
                let n = usize::try_from(self.i32()?).map_err(|_| "negative length")?;
                self.text(n)?
            }
            b')' | b'(' => {
                let n = if kind == b')' { self.take(1)?[0] as usize } else { usize::try_from(self.i32()?).map_err(|_| "negative length")? };
                let mut items = Vec::new();
                for _ in 0..n {
                    items.push(self.value()?);
                }
                Value::Tuple(items)
            }
            b'r' => {
                let i = usize::try_from(self.i32()?).map_err(|_| "negative ref")?;
                return self.refs.get(i).cloned().flatten().ok_or_else(|| "bad ref".to_string());
            }
            other => return Err(format!("marshal type {other:#x} not handled")),
        };
        if let Some(i) = slot {
            self.refs[i] = Some(v.clone());
        }
        Ok(v)
    }
}

/// marshal.loads of the server's reply -> (exit code, stdout, stderr).
pub fn decode_reply(b: &[u8]) -> Result<(i64, String, String), String> {
    let mut r = Reader { b, at: 0, refs: Vec::new() };
    match r.value()? {
        Value::Tuple(t) if t.len() == 3 => match (&t[0], &t[1], &t[2]) {
            (Value::Int(c), Value::Str(o), Value::Str(e)) => Ok((*c, o.clone(), e.clone())),
            _ => Err("reply fields have the wrong types".into()),
        },
        _ => Err("reply is not a 3-tuple".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn unhex(s: &str) -> Vec<u8> {
        (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
    }

    // bytes below are Python's marshal.dumps output (see the repo's tests/test_hook_rust_parity.py)
    #[test]
    fn decodes_python_replies() {
        assert_eq!(decode_reply(&unhex("a903e900000000da007202000000")).unwrap(), (0, "".into(), "".into()));
        assert_eq!(
            decode_reply(&unhex("a903e902000000f50700000068c3a96c6c6f0ada03657272")).unwrap(),
            (2, "h\u{e9}llo\n".into(), "err".into())
        );
        // the same string twice: the second is a reference to the first
        assert_eq!(decode_reply(&unhex("2903e900000000da036162637201000000")).unwrap(), (0, "abc".into(), "abc".into()));
    }

    #[test]
    fn refuses_what_it_does_not_know() {
        assert!(decode_reply(&unhex("a903")).is_err());
        assert!(decode_reply(&unhex("5a")).is_err());
        assert!(decode_reply(&unhex("7b30")).is_err());
    }

    #[test]
    fn encodes_the_call_like_python() {
        // marshal.dumps(("m", b"da", "C:/w", {"A": "B"}, 12, 34)) differs only in the cheaper type codes Python picks
        // for short or interned strings; the decoding side (Python) accepts every form, so the proof is the bytes of
        // THIS encoder, read back by Python in tests/test_hook_rust_parity.py.
        let b = encode_call("m", b"da", "C:/w", &[("A".into(), "B".into())], 12, 34);
        assert_eq!(b[0], b'(');
        assert_eq!(*b.last().unwrap(), 0);
        assert!(b.windows(2).any(|w| w == [b'{', b'u']));
    }
}
