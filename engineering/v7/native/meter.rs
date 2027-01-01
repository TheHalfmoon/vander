use std::io::{self, Read, Write};

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut buf = [0; 16];
    while input.read(&mut buf[..1])? != 0 {
        input.read_exact(&mut buf[1..])?;
        let cpu = u64::from_le_bytes(buf[..8].try_into().unwrap());
        let ram = u64::from_le_bytes(buf[8..].try_into().unwrap());
        assert!(cpu <= 10_000_000_000 && ram <= 100_000_000_000_000);
        output.write_all(&(cpu * 25_600_000 + ram * 8000).to_le_bytes())?;
        output.flush()?;
    }
    Ok(())
}
