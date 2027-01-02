//! Fuel for a browser: rewrites a bot's module so that it counts its own fuel the way the arena's
//! wasmtime does (libaw-arena docs/bot-abi.md): one per instruction, none for nop, drop, block,
//! loop, unreachable, return, else and end, one more per call, and one per byte of a bulk memory
//! operation. It traps when the count passes the budget, at a function's start or a loop's.
//! tests/parity checks the count against the arena itself.
//!
//! The count is a mutable i64 global, exported as `FUEL`: it starts at minus the budget and the
//! bot is out of fuel once it reaches 0.
//!
//! The module's memory becomes an import, libaw.memory, so that the page can wipe one and use it again. A browser reserves gigabytes
//! of addresses for each memory and gives them back late: with a new one for every decision they run out within a hundred games.
//! The bot can't tell: memory.size and memory.grow go by a count of its own (exported as `PAGES`), which starts at the
//! module's size each time. Only a bot that reads past the end of its memory could: it may find zeros there instead of trapping.

use std::ops::Range;
use wasmparser::{BinaryReader, Operator, Parser, Payload, TypeRef};

pub const FUEL: &str = "__fuel";
pub const PAGES: &str = "__pages";
/// The custom section with the pages a bot starts with, a u32.
pub const START: &str = "pages";
/// 64 MiB in wasm pages.
const MAX_PAGES: u64 = 1024;

fn leb(mut v: u64, out: &mut Vec<u8>) {
    loop {
        let b = (v & 0x7f) as u8;
        v >>= 7;
        if v == 0 {
            out.push(b);
            return;
        }
        out.push(b | 0x80);
    }
}
fn sleb(mut v: i64, out: &mut Vec<u8>) {
    loop {
        let b = (v & 0x7f) as u8;
        v >>= 7;
        if (v == 0 && b & 0x40 == 0) || (v == -1 && b & 0x40 != 0) {
            out.push(b);
            return;
        }
        out.push(b | 0x80);
    }
}

fn us(r: Range<u64>) -> Range<usize> {
    r.start as usize..r.end as usize
}

/// Where a metered byte came from: pairs of (offset in the metered module, offset in the original).
pub type Places = Vec<(u32, u32)>;

struct Frame {
    /// Whether the code around it was reachable when it began.
    live: bool,
    /// Whether a reachable branch leaves through its end.
    left: bool,
    is_loop: bool,
    is_if: bool,
    has_else: bool,
}

fn cost(op: &Operator) -> i64 {
    use Operator::*;
    match op {
        Nop | Drop | Block { .. } | Loop { .. } | Unreachable | Return | Else | End => 0,
        _ => 1,
    }
}

struct Code<'a> {
    fuel: u32,
    /// The most pages the module may have.
    most: u64,
    out: Vec<u8>,
    places: Places,
    wasm: &'a [u8],
}
impl Code<'_> {
    fn charge(&mut self, n: &mut i64) {
        if *n == 0 {
            return;
        }
        self.out.push(0x23); // global.get
        leb(self.fuel as u64, &mut self.out);
        self.out.push(0x42); // i64.const
        sleb(*n, &mut self.out);
        self.out.extend([0x7c, 0x24]); // i64.add, global.set
        leb(self.fuel as u64, &mut self.out);
        *n = 0;
    }
    /// Traps once the budget is used.
    fn check(&mut self) {
        self.out.push(0x23);
        leb(self.fuel as u64, &mut self.out);
        self.out.extend([0x42, 0, 0x59, 0x04, 0x40, 0x00, 0x0b]); // i64.const 0, i64.ge_s, if, unreachable, end
    }
    fn copy(&mut self, r: Range<usize>) {
        self.places.push((self.out.len() as u32, r.start as u32));
        self.out.extend_from_slice(&self.wasm[r]);
    }
    /// The bot's own page count: its global is the one after the fuel's.
    fn pages(&mut self, op: u8) {
        self.out.push(op);
        leb(self.fuel as u64 + 1, &mut self.out);
    }
    /// memory.grow by what's in local `n`, on the bot's own count; the memory itself grows only when it isn't that big yet.
    fn grow(&mut self, n: u32) {
        let most = self.most;
        let sum = |c: &mut Self| {
            c.pages(0x23);
            c.local(0x20, n);
            c.out.push(0x6a); // i32.add
        };
        self.local(0x20, n);
        self.out.push(0x41); // i32.const
        sleb(most as i64, &mut self.out);
        self.pages(0x23);
        self.out.extend([0x6b, 0x4b, 0x04, 0x7f, 0x41, 0x7f, 0x05]); // i32.sub, i32.gt_u, if i32: i32.const -1, else
        sum(self);
        self.out.extend([0x3f, 0, 0x4b, 0x04, 0x7f]); // memory.size, i32.gt_u, if i32
        sum(self);
        self.out.extend([0x3f, 0, 0x6b, 0x40, 0, 0x41, 0x7f, 0x46, 0x05, 0x41, 0, 0x0b]); // memory.size, i32.sub, memory.grow, i32.const -1, i32.eq, else i32.const 0, end
        self.out.extend([0x04, 0x7f, 0x41, 0x7f, 0x05]); // if i32: i32.const -1, else
        self.pages(0x23);
        sum(self);
        self.pages(0x24);
        self.out.extend([0x0b, 0x0b]);
    }
    fn local(&mut self, op: u8, i: u32) {
        self.out.push(op);
        leb(i as u64, &mut self.out);
    }
    /// Charges the i32 in local `n`, then checks.
    fn charge_local(&mut self, n: u32) {
        self.out.push(0x23);
        leb(self.fuel as u64, &mut self.out);
        self.local(0x20, n);
        self.out.extend([0xad, 0x7c, 0x24]); // i64.extend_i32_u, i64.add, global.set
        leb(self.fuel as u64, &mut self.out);
        self.check();
    }
}

fn body(wasm: &[u8], b: &wasmparser::FunctionBody, params: u32, fuel: u32, most: u64) -> Result<(Vec<u8>, Places), String> {
    let e = |x: wasmparser::BinaryReaderError| x.to_string();
    let mut c = Code { fuel, most, out: vec![], places: vec![], wasm };
    let mut locals = vec![];
    let mut n_locals = params as u64;
    for l in b.get_locals_reader().map_err(e)? {
        let (n, t) = l.map_err(e)?;
        n_locals += n as u64;
        locals.push((n, t));
    }
    let ops = b.get_operators_reader().map_err(e)?;
    // Two more i32s, for a bulk operation's length and what memory.grow answers.
    let decl = us(b.range().start..ops.original_position());
    let mut r = BinaryReader::new(&wasm[decl.clone()], decl.start as u64);
    r.read_var_u32().map_err(e)?;
    leb(locals.len() as u64 + 1, &mut c.out);
    let rest = r.original_position() as usize..decl.end;
    c.out.extend_from_slice(&wasm[rest]);
    c.out.extend([2, 0x7f]);
    let (len, got) = (n_locals as u32, n_locals as u32 + 1);

    let mut pend = 1i64; // a call costs one even when the function is empty
    c.charge(&mut pend);
    c.check();
    let mut frames = vec![Frame { live: true, left: false, is_loop: false, is_if: false, has_else: false }];
    let mut live = true;
    let ops = ops.into_iter_with_offsets().collect::<Result<Vec<_>, _>>().map_err(e)?;
    for (i, (op, at)) in ops.iter().enumerate() {
        let at = *at as usize;
        let end = ops.get(i + 1).map_or(b.range().end as usize, |n| n.1 as usize);
        if live {
            pend += cost(op);
        }
        let leave = |frames: &mut Vec<Frame>, depth: u32| {
            if live {
                let i = frames.len().checked_sub(1 + depth as usize);
                if let Some(f) = i.and_then(|i| frames.get_mut(i)) {
                    f.left = true;
                }
            }
        };
        use Operator::*;
        match op {
            Block { .. } => {
                frames.push(Frame { live, left: false, is_loop: false, is_if: false, has_else: false });
                c.copy(at..end);
            }
            Loop { .. } => {
                c.charge(&mut pend);
                c.copy(at..end);
                if live {
                    c.check();
                }
                frames.push(Frame { live, left: false, is_loop: true, is_if: false, has_else: false });
            }
            If { .. } => {
                c.charge(&mut pend);
                c.copy(at..end);
                frames.push(Frame { live, left: false, is_loop: false, is_if: true, has_else: false });
            }
            Else => {
                c.charge(&mut pend);
                c.copy(at..end);
                let f = frames.last_mut().ok_or("bad else")?;
                f.has_else = true;
                f.left |= live;
                live = f.live;
            }
            End => {
                c.charge(&mut pend);
                c.copy(at..end);
                let f = frames.pop().ok_or("bad end")?;
                live = f.live && (live || (f.left && !f.is_loop) || (f.is_if && !f.has_else));
            }
            Br { relative_depth } => {
                leave(&mut frames, *relative_depth);
                c.charge(&mut pend);
                c.copy(at..end);
                live = false;
            }
            BrIf { relative_depth } => {
                leave(&mut frames, *relative_depth);
                c.charge(&mut pend);
                c.copy(at..end);
            }
            BrTable { targets } => {
                for t in targets.targets() {
                    leave(&mut frames, t.map_err(e)?);
                }
                leave(&mut frames, targets.default());
                c.charge(&mut pend);
                c.copy(at..end);
                live = false;
            }
            Return | Unreachable => {
                c.charge(&mut pend);
                c.copy(at..end);
                live = false;
            }
            ReturnCall { .. } | ReturnCallIndirect { .. } => {
                c.charge(&mut pend);
                c.copy(at..end);
                live = false;
            }
            Call { .. } | CallIndirect { .. } => {
                c.charge(&mut pend);
                c.copy(at..end);
            }
            MemoryCopy { .. } | MemoryFill { .. } | MemoryInit { .. } if live => {
                c.local(0x22, len); // local.tee
                c.copy(at..end);
                c.charge(&mut pend);
                c.charge_local(len);
            }
            MemoryGrow { .. } if live => {
                c.local(0x21, len); // local.set
                c.places.push((c.out.len() as u32, at as u32));
                c.grow(len);
                c.local(0x21, got);
                c.charge(&mut pend);
                c.local(0x20, got);
                c.out.extend([0x41, 0x7f, 0x47, 0x04, 0x40]); // i32.const -1, i32.ne, if
                c.charge_local(len);
                c.out.push(0x0b);
                c.local(0x20, got);
            }
            MemorySize { .. } if live => {
                c.places.push((c.out.len() as u32, at as u32));
                c.pages(0x23);
            }
            _ => c.copy(at..end),
        }
    }
    Ok((c.out, c.places))
}

fn section(out: &mut Vec<u8>, id: u8, data: &[u8]) {
    out.push(id);
    leb(data.len() as u64, out);
    out.extend_from_slice(data);
}

/// The metered module, and where its instructions were in `wasm`.
pub fn meter(wasm: &[u8], budget: i64) -> Result<(Vec<u8>, Places), String> {
    let e = |x: wasmparser::BinaryReaderError| format!("not a module this page can read: {x}");
    let (mut params_of, mut funcs) = (vec![], vec![]);
    let (mut globals, mut exports, mut memories) = (0u32, 0u32, vec![]);
    let (mut imports, mut import_body): (u32, &[u8]) = (0, &[]);
    let (mut global_body, mut export_body): (&[u8], &[u8]) = (&[], &[]);
    let mut bodies = vec![];
    let mut raw: Vec<(u8, Range<usize>)> = vec![];
    let (mut data_bytes, mut segments, mut start_fn) = (0i64, 0i64, 0i64);
    for p in Parser::new(0).parse_all(wasm) {
        let p = p.map_err(e)?;
        match &p {
            Payload::TypeSection(s) => {
                for t in s.clone().into_iter_err_on_gc_types() {
                    params_of.push(t.map_err(e)?.params().len() as u32);
                }
            }
            Payload::ImportSection(s) => {
                imports = s.count();
                let mut r = BinaryReader::new(&wasm[us(s.range())], s.range().start);
                r.read_var_u32().map_err(e)?;
                import_body = &wasm[us(r.original_position()..s.range().end)];
                for i in s.clone().into_imports() {
                    let i = i.map_err(e)?;
                    if (i.module, i.name) != ("libaw", "ask") {
                        return Err(format!("imports {}.{}: bots may import only libaw.ask", i.module, i.name));
                    }
                    if !matches!(i.ty, TypeRef::Func(_)) {
                        return Err("libaw.ask has to be a function".into());
                    }
                }
            }
            Payload::FunctionSection(s) => {
                for f in s.clone() {
                    funcs.push(f.map_err(e)?);
                }
            }
            Payload::MemorySection(s) => {
                for m in s.clone() {
                    memories.push(m.map_err(e)?);
                }
            }
            Payload::GlobalSection(s) => {
                globals = s.count();
                let mut r = BinaryReader::new(&wasm[us(s.range())], s.range().start);
                r.read_var_u32().map_err(e)?;
                global_body = &wasm[us(r.original_position()..s.range().end)];
            }
            Payload::ExportSection(s) => {
                exports = s.count();
                let mut r = BinaryReader::new(&wasm[us(s.range())], s.range().start);
                r.read_var_u32().map_err(e)?;
                export_body = &wasm[us(r.original_position()..s.range().end)];
            }
            Payload::DataSection(s) => {
                for d in s.clone() {
                    let d = d.map_err(e)?;
                    if let wasmparser::DataKind::Active { .. } = d.kind {
                        data_bytes += d.data.len() as i64;
                        segments += 1;
                    }
                }
            }
            Payload::StartSection { .. } => start_fn = 1,
            Payload::CodeSectionEntry(b) => bodies.push(b.clone()),
            _ => {}
        }
        if let Some((id, range)) = p.as_section() {
            if id != 0 {
                raw.push((id, us(range)));
            }
        }
    }
    let [memory] = memories[..] else {
        return Err("the bot has no memory, or more than one".into());
    };
    if memory.initial > MAX_PAGES {
        return Err("the bot starts with more than 64 MiB of memory".into());
    }
    let most = memory.maximum.unwrap_or(MAX_PAGES).min(MAX_PAGES);
    let mut head = vec![];
    let mut code = vec![];
    leb(bodies.len() as u64, &mut code);
    let mut places = vec![];
    for (i, b) in bodies.iter().enumerate() {
        let params = funcs.get(i).and_then(|t| params_of.get(*t as usize)).copied().ok_or("a function has no type")?;
        let (f, ps) = body(wasm, b, params, globals, most)?;
        leb(f.len() as u64, &mut code);
        let base = code.len() as u32;
        places.extend(ps.into_iter().map(|(a, z)| (a + base, z)));
        code.extend(f);
    }
    // wasmtime 50 sets a module up in a function of its own: a call, each data segment with its bytes, and the start call.
    let start = -budget + if segments + start_fn > 0 { 1 + segments + data_bytes + start_fn } else { 0 };
    let mut glob = vec![];
    leb(globals as u64 + 2, &mut glob);
    glob.extend_from_slice(global_body);
    glob.extend([0x7e, 1, 0x42]); // mutable i64
    sleb(start, &mut glob);
    glob.push(0x0b);
    glob.extend([0x7f, 1, 0x41]); // mutable i32
    sleb(memory.initial as i64, &mut glob);
    glob.push(0x0b);
    let mut exp = vec![];
    leb(exports as u64 + 2, &mut exp);
    exp.extend_from_slice(export_body);
    let name = |n: &str, out: &mut Vec<u8>| {
        leb(n.len() as u64, out);
        out.extend_from_slice(n.as_bytes());
    };
    for (n, at) in [(FUEL, globals), (PAGES, globals + 1)] {
        name(n, &mut exp);
        exp.push(3);
        leb(at as u64, &mut exp);
    }
    let mut imp = vec![];
    leb(imports as u64 + 1, &mut imp);
    imp.extend_from_slice(import_body);
    name("libaw", &mut imp);
    name("memory", &mut imp);
    imp.extend([2, 1]); // a memory with a maximum
    leb(memory.initial, &mut imp);
    leb(MAX_PAGES, &mut imp);
    let mut first = vec![];
    name(START, &mut first);
    first.extend((memory.initial as u32).to_le_bytes());

    head.extend_from_slice(b"\0asm\x01\0\0\0");
    // Sections in the order the format wants; import (2), global (6) and export (7) are there even if they weren't.
    let order = |id: u8| [1u8, 2, 3, 4, 5, 13, 6, 7, 8, 9, 12, 10, 11].iter().position(|x| *x == id).unwrap_or(99);
    let mut ids: Vec<u8> = raw.iter().map(|r| r.0).filter(|i| *i != 5).chain([2, 6, 7]).collect();
    ids.sort_by_key(|i| order(*i));
    ids.dedup();
    let mut out = head;
    section(&mut out, 0, &first);
    for id in ids {
        match id {
            2 => section(&mut out, 2, &imp),
            6 => section(&mut out, 6, &glob),
            7 => section(&mut out, 7, &exp),
            10 => {
                out.push(10);
                leb(code.len() as u64, &mut out);
                let base = out.len() as u32;
                for p in &mut places {
                    p.0 += base;
                }
                out.extend_from_slice(&code);
            }
            _ => {
                let r = &raw.iter().find(|r| r.0 == id).unwrap().1;
                section(&mut out, id, &wasm[r.clone()]);
            }
        }
    }
    Ok((out, places))
}

/// The original offset of the instruction at `at` in the metered module.
pub fn original(places: &Places, at: u32) -> Option<u32> {
    let i = places.partition_point(|p| p.0 <= at);
    (i > 0).then(|| places[i - 1].1)
}
