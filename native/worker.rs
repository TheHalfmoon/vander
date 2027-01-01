use std::io::{self, BufRead, Write};
fn main() {
    println!("ready");
    for line in io::stdin().lock().lines() {
        let s = line.unwrap();
        let (&kind, chars) = s.as_bytes().split_first().unwrap();
        assert!(chars.len() <= 128 && chars.iter().all(|c| (b'a'..=b'p').contains(c)));
        let mut groups: [Vec<usize>; 16] = Default::default();
        let mut order = vec![];
        let mut limits = [207, 206, 205, 204, 203, 202, 201, 200];
        let mut latest = [0; 4];
        let mut out = Vec::new();
        let mut frames = String::new();
        for (i, c) in chars.iter().enumerate() {
            let x = (c - b'a') as usize;
            match kind {
                b's' => {
                    if groups[x].is_empty() {
                        order.push(x);
                    }
                    groups[x].push(i);
                }
                b'm' => out.push((x * 25600000 + (x + 1) * 32768000).to_string()),
                b'b' => {
                    let ok = limits.iter().all(|r| x <= *r);
                    if ok {
                        for r in &mut limits {
                            *r -= x;
                        }
                    }
                    out.push((ok as u8).to_string());
                }
                b'l' => out.push(["pending", "failed", "succeeded"][x % 3].to_string()),
                b'u' => {
                    let slot = &mut latest[x % 4];
                    *slot = (*slot).max(x / 4);
                    out.push(slot.to_string());
                }
                b'q' => out.push((x + 1).to_string()),
                b'j' => frames.push_str(&format!("data: {{\"seq\": {x}}}\n\n")),
                b'h' => out.push(
                    match (x % 2, x % 3) {
                        (1, 0) => "RETIRED",
                        (0, 1) => "ADOPT",
                        _ => "QUARANTINE",
                    }
                    .to_string(),
                ),
                _ => panic!("unknown kernel"),
            }
        }
        if kind == b's' {
            for n in 0..groups.iter().map(Vec::len).max().unwrap() {
                for &tenant in &order {
                    if let Some(i) = groups[tenant].get(n) {
                        out.push(i.to_string());
                    }
                }
            }
        }
        println!("{}{}", frames, out.join(" "));
        io::stdout().flush().unwrap();
    }
}
