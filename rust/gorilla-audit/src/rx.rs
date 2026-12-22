//! A small backtracking regular-expression matcher, std only, for the patterns of the policy files (refusals_policy.yaml):
//! literals, `.`, classes `[a-z\d]`, `\d \D \w \W \s \S \b \B`, groups `( )` and `(?: )`, alternation `|`, `* + ? {n} {n,m}`,
//! look-ahead `(?= )` and `(?! )`, `^` and `$`. Case-insensitive, like the Python patterns here (re.I). Nothing else is
//! accepted: a pattern with anything else does not compile (None), never a silent guess.

#[derive(Clone, Debug)]
enum Item { R(char, char), Digit(bool), Word(bool), Space(bool) }

#[derive(Clone, Debug)]
enum Node { Lit(char), Any, Set(Vec<Item>, bool), Start, End, Bound(bool), Group(Alt), Look(bool, Alt), Rep(Box<Node>, usize, usize) }

type Alt = Vec<Vec<Node>>;

pub struct Rx { alt: Alt }

fn is_word(c: char) -> bool { c.is_alphanumeric() || c == '_' }

fn esc(c: char) -> char { match c { 'n' => '\n', 't' => '\t', 'r' => '\r', x => x } }

struct P { c: Vec<char>, i: usize }

impl P {
    fn alt(&mut self, nested: bool) -> Option<Alt> {
        let mut out: Alt = vec![vec![]];
        while self.i < self.c.len() {
            let ch = self.c[self.i];
            match ch {
                ')' => { if nested { return Some(out); } return None; }
                '|' => { self.i += 1; out.push(vec![]); continue; }
                _ => {}
            }
            let atom = self.atom()?;
            let atom = self.quant(atom)?;
            out.last_mut()?.push(atom);
        }
        if nested { None } else { Some(out) }
    }

    fn atom(&mut self) -> Option<Node> {
        let ch = self.c[self.i];
        self.i += 1;
        Some(match ch {
            '^' => Node::Start,
            '$' => Node::End,
            '.' => Node::Any,
            '(' => {
                let mut look = None;
                if self.c.get(self.i) == Some(&'?') {
                    match (self.c.get(self.i + 1), self.c.get(self.i + 2)) {
                        (Some(':'), _) => { self.i += 2; }
                        (Some('='), _) => { self.i += 2; look = Some(false); }
                        (Some('!'), _) => { self.i += 2; look = Some(true); }
                        _ => return None,
                    }
                }
                let a = self.alt(true)?;
                if self.c.get(self.i) != Some(&')') { return None; }
                self.i += 1;
                match look { Some(neg) => Node::Look(neg, a), None => Node::Group(a) }
            }
            '[' => {
                let neg = self.c.get(self.i) == Some(&'^');
                if neg { self.i += 1; }
                let mut set = vec![];
                let mut first = true;
                loop {
                    let mut x = *self.c.get(self.i)?;
                    if x == ']' && !first { self.i += 1; break; }
                    first = false;
                    self.i += 1;
                    if x == '\\' {
                        let e = *self.c.get(self.i)?;
                        self.i += 1;
                        match e {
                            'd' => { set.push(Item::Digit(true)); continue; }
                            'D' => { set.push(Item::Digit(false)); continue; }
                            'w' => { set.push(Item::Word(true)); continue; }
                            'W' => { set.push(Item::Word(false)); continue; }
                            's' => { set.push(Item::Space(true)); continue; }
                            'S' => { set.push(Item::Space(false)); continue; }
                            e => x = esc(e),
                        }
                    }
                    if self.c.get(self.i) == Some(&'-') && self.c.get(self.i + 1).map_or(false, |y| *y != ']') {
                        let mut hi = self.c[self.i + 1];
                        self.i += 2;
                        if hi == '\\' { hi = esc(*self.c.get(self.i)?); self.i += 1; }
                        set.push(Item::R(x, hi));
                    } else { set.push(Item::R(x, x)); }
                }
                Node::Set(set, neg)
            }
            '\\' => {
                let e = *self.c.get(self.i)?;
                self.i += 1;
                match e {
                    'd' => Node::Set(vec![Item::Digit(true)], false),
                    'D' => Node::Set(vec![Item::Digit(false)], false),
                    'w' => Node::Set(vec![Item::Word(true)], false),
                    'W' => Node::Set(vec![Item::Word(false)], false),
                    's' => Node::Set(vec![Item::Space(true)], false),
                    'S' => Node::Set(vec![Item::Space(false)], false),
                    'b' => Node::Bound(true),
                    'B' => Node::Bound(false),
                    e => Node::Lit(esc(e)),
                }
            }
            '*' | '+' | '?' | '{' | ')' | '|' | ']' => return None,
            x => Node::Lit(x),
        })
    }

    fn quant(&mut self, a: Node) -> Option<Node> {
        let (lo, hi) = match self.c.get(self.i) {
            Some('*') => { self.i += 1; (0, usize::MAX) }
            Some('+') => { self.i += 1; (1, usize::MAX) }
            Some('?') => { self.i += 1; (0, 1) }
            Some('{') => {
                let end = self.c[self.i..].iter().position(|x| *x == '}')? + self.i;
                let body: String = self.c[self.i + 1..end].iter().collect();
                self.i = end + 1;
                match body.split_once(',') {
                    Some((x, y)) => (x.trim().parse().ok()?, if y.trim().is_empty() { usize::MAX } else { y.trim().parse().ok()? }),
                    None => { let n: usize = body.trim().parse().ok()?; (n, n) }
                }
            }
            _ => return Some(a),
        };
        if self.c.get(self.i) == Some(&'?') { return None; } // lazy quantifiers are not here
        Some(Node::Rep(Box::new(a), lo, hi))
    }
}

fn item_ok(it: &Item, c: char) -> bool {
    match it {
        Item::R(a, b) => *a <= c && c <= *b,
        Item::Digit(p) => c.is_ascii_digit() == *p,
        Item::Word(p) => is_word(c) == *p,
        Item::Space(p) => c.is_whitespace() == *p,
    }
}

type K<'a> = &'a mut dyn FnMut(usize) -> bool;

fn seq(n: &[Node], s: &[char], pos: usize, k: K) -> bool {
    let Some(first) = n.first() else { return k(pos) };
    let rest = &n[1..];
    match first {
        Node::Lit(c) => pos < s.len() && s[pos] == *c && seq(rest, s, pos + 1, k),
        Node::Any => pos < s.len() && s[pos] != '\n' && seq(rest, s, pos + 1, k),
        Node::Set(set, neg) => pos < s.len() && (set.iter().any(|i| item_ok(i, s[pos])) != *neg) && seq(rest, s, pos + 1, k),
        Node::Start => pos == 0 && seq(rest, s, pos, k),
        Node::End => (pos == s.len() || (pos + 1 == s.len() && s[pos] == '\n')) && seq(rest, s, pos, k),
        Node::Bound(want) => {
            let l = pos > 0 && is_word(s[pos - 1]);
            let r = pos < s.len() && is_word(s[pos]);
            ((l != r) == *want) && seq(rest, s, pos, k)
        }
        Node::Group(alt) => {
            for b in alt {
                if seq(b, s, pos, &mut |p| seq(rest, s, p, k)) { return true; }
            }
            false
        }
        Node::Look(neg, alt) => {
            let hit = alt.iter().any(|b| seq(b, s, pos, &mut |_| true));
            hit != *neg && seq(rest, s, pos, k)
        }
        Node::Rep(inner, lo, hi) => rep(inner, *lo, *hi, 0, rest, s, pos, k),
    }
}

#[allow(clippy::too_many_arguments)]
fn rep(inner: &Node, lo: usize, hi: usize, count: usize, rest: &[Node], s: &[char], pos: usize, k: K) -> bool {
    if count < hi {
        let one = std::slice::from_ref(inner);
        let hit = seq(one, s, pos, &mut |p| {
            if p == pos && count >= lo { return false; } // an empty repeat adds nothing
            rep(inner, lo, hi, count + 1, rest, s, p, k)
        });
        if hit { return true; }
    }
    count >= lo && seq(rest, s, pos, k)
}

impl Rx {
    pub fn new(p: &str) -> Option<Rx> {
        let mut parser = P { c: p.to_lowercase().chars().collect(), i: 0 };
        Some(Rx { alt: parser.alt(false)? })
    }
    fn at(&self, s: &[char], pos: usize) -> bool { self.alt.iter().any(|b| seq(b, s, pos, &mut |_| true)) }
    /// re.search
    pub fn search(&self, text: &str) -> bool {
        let s: Vec<char> = text.to_lowercase().chars().collect();
        (0..=s.len()).any(|i| self.at(&s, i))
    }
    /// re.match: from the start only
    pub fn starts(&self, text: &str) -> bool {
        let s: Vec<char> = text.to_lowercase().chars().collect();
        self.at(&s, 0)
    }
}

#[cfg(test)]
mod tests {
    use super::Rx;
    #[test]
    fn the_policy_shapes_match_like_python() {
        let r = Rx::new(r"git\s+(status|log)(?![\w-])").unwrap();
        assert!(r.starts("git  status") && r.starts("GIT log -3") && !r.starts("git status-x") && !r.starts("x git log"));
        assert!(Rx::new(r"fieldkit\s+(ship\s+(release-ready|status)|\S+\s+(status|list))(?![\w-])").unwrap().starts("fieldkit ship status"));
        assert!(Rx::new(r"\bm{10}\b").unwrap().search("a mmmmmmmmmm b") && !Rx::new(r"\bm{10}\b").unwrap().search("mmmmmmmmm"));
        assert!(Rx::new(r"sync(?!\s+--apply)").unwrap().search("sync --x") && !Rx::new(r"sync(?!\s+--apply)").unwrap().search("sync --apply"));
        assert!(Rx::new("(a").is_none() && Rx::new("a)").is_none() && Rx::new("a*?").is_none());
    }
}
