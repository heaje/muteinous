use std::env;
use std::io::{self, Read, Write};
use std::time::Instant;

const MAX_INPUT: u64 = 32 * 1024 * 1024;
const MAX_OUTPUT: i64 = 128 * 1024 * 1024;

#[derive(Clone, Copy)]
enum Decoder {
    Oozextract,
    Lztans,
}

fn read_exact_or_eof<R: Read>(reader: &mut R, buffer: &mut [u8]) -> io::Result<bool> {
    let mut filled = 0;
    while filled < buffer.len() {
        match reader.read(&mut buffer[filled..])? {
            0 if filled == 0 => return Ok(false),
            0 => return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "short read")),
            count => filled += count,
        }
    }
    Ok(true)
}

fn send<W: Write>(writer: &mut W, status: u8, output: &[u8], seconds: f64) -> io::Result<()> {
    writer.write_all(&[status])?;
    writer.write_all(&(output.len() as u64).to_le_bytes())?;
    writer.write_all(&seconds.to_le_bytes())?;
    writer.write_all(output)?;
    writer.flush()
}

fn decode(decoder: Decoder, input: &[u8], output: &mut [u8]) -> Result<usize, String> {
    match decoder {
        Decoder::Oozextract => oozextract::Extractor::new()
            .read_from_slice(input, output)
            .map_err(|error| error.to_string()),
        // lztans reports compressed input bytes consumed, not decoded output
        // length. A successful decode fills the destination buffer.
        Decoder::Lztans => lztans::decode(input, output)
            .map(|_| output.len())
            .map_err(|error| error.to_string()),
    }
}

fn serve(decoder: Decoder) -> io::Result<()> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut source = stdin.lock();
    let mut target = stdout.lock();

    let hello = format!("{{\"pid\":{}}}", std::process::id());
    target.write_all(b"H")?;
    target.write_all(&(hello.len() as u32).to_le_bytes())?;
    target.write_all(hello.as_bytes())?;
    target.flush()?;

    loop {
        let mut header = [0u8; 16];
        if !read_exact_or_eof(&mut source, &mut header)? {
            return Ok(());
        }
        let input_size = u64::from_le_bytes(header[..8].try_into().unwrap());
        let output_size = i64::from_le_bytes(header[8..].try_into().unwrap());
        if input_size > MAX_INPUT {
            send(&mut target, b'R', &[], 0.0)?;
            return Ok(());
        }
        let mut compressed = vec![0; input_size as usize];
        if !read_exact_or_eof(&mut source, &mut compressed)? {
            return Ok(());
        }
        if output_size <= 0 || output_size > MAX_OUTPUT {
            send(&mut target, b'R', &[], 0.0)?;
            continue;
        }

        let mut output = vec![0; output_size as usize];
        let start = Instant::now();
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            decode(decoder, &compressed, &mut output)
        }));
        let elapsed = start.elapsed().as_secs_f64();
        match result {
            Ok(Ok(size)) if size <= output.len() => {
                send(&mut target, b'O', &output[..size], elapsed)?;
            }
            Ok(_) => send(&mut target, b'E', &[], elapsed)?,
            Err(_) => send(&mut target, b'P', &[], elapsed)?,
        }
    }
}

fn main() -> io::Result<()> {
    let decoder = match env::args().nth(1).as_deref() {
        Some("oozextract") => Decoder::Oozextract,
        Some("lztans") => Decoder::Lztans,
        _ => {
            eprintln!("usage: rust_compare <oozextract|lztans>");
            std::process::exit(2);
        }
    };
    serve(decoder)
}
