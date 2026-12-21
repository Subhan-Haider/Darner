//! Warm-cache sequential I/O plus checksum work. No title data or input paths.
//! rustc --edition=2024 -O tools/storage_probe.rs -o target/storage_probe.exe
use std::fs::{File, OpenOptions, remove_file};
use std::io::{self, Read, Seek, Write};
use std::path::PathBuf;
use std::sync::mpsc::sync_channel;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

const BLOCK: usize = 256 * 1024;
const BLOCKS: usize = 256;
const TRIALS: usize = 7;

struct Scratch(PathBuf);

impl Drop for Scratch {
    fn drop(&mut self) {
        if let Err(error) = remove_file(&self.0) {
            eprintln!("Could not remove scratch file {:?}: {error}", self.0);
        }
    }
}

fn scratch() -> io::Result<(Scratch, File)> {
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(io::Error::other)?
        .as_nanos();
    let path =
        std::env::temp_dir().join(format!("darner-probe-{}-{stamp}.tmp", std::process::id()));
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .open(&path)?;
    Ok((Scratch(path), file))
}

fn digest(mut hash: u64, bytes: &[u8]) -> u64 {
    for chunk in bytes.chunks_exact(8) {
        hash = hash
            .rotate_left(7)
            .wrapping_add(u64::from_le_bytes(chunk.try_into().unwrap()));
    }
    hash
}

fn generate(file: &mut File, blocks: usize) -> io::Result<u64> {
    let mut buf = vec![0; BLOCK];
    let (mut seed, mut sum) = (0x847d2013u64, 0);
    for _ in 0..blocks {
        for word in buf.chunks_exact_mut(8) {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            word.copy_from_slice(&seed.to_le_bytes());
        }
        file.write_all(&buf)?;
        sum = digest(sum, &buf);
    }
    file.sync_all()?;
    Ok(sum)
}

fn serial(input: &mut impl Read, blocks: usize) -> io::Result<u64> {
    let mut buf = vec![0; BLOCK];
    let mut sum = 0;
    for _ in 0..blocks {
        input.read_exact(&mut buf)?;
        sum = digest(sum, &buf);
    }
    Ok(sum)
}

// Two reusable buffers total. At most one read can overlap the consumer.
fn prefetch(input: &mut (impl Read + Send), blocks: usize) -> io::Result<u64> {
    std::thread::scope(|scope| {
        let (give, free) = sync_channel(2);
        let (send, ready) = sync_channel(1);
        let closed = |_| io::Error::other("buffer channel closed");
        for _ in 0..2 {
            give.send(vec![0; BLOCK]).map_err(closed)?;
        }
        let worker = scope.spawn(move || -> io::Result<()> {
            for _ in 0..blocks {
                let mut buf = free
                    .recv()
                    .map_err(|_| io::Error::other("consumer exited"))?;
                input.read_exact(&mut buf)?;
                send.send(buf).map_err(closed)?;
            }
            Ok(())
        });
        let mut sum = 0;
        for buf in ready {
            sum = digest(sum, &buf);
            // The reader may already have finished after sending the last block.
            let _ = give.send(buf);
        }
        worker
            .join()
            .map_err(|_| io::Error::other("reader panicked"))??;
        Ok(sum)
    })
}

fn run(file: &mut File) -> io::Result<()> {
    let expected = generate(file, BLOCKS)?;
    println!("64 MiB synthetic file, warm cache, 256 KiB blocks, checksum {expected:016x}");
    let mut samples = [[0.0; TRIALS]; 2];
    for trial in 0..=TRIALS {
        for mode in [trial % 2, 1 - trial % 2] {
            file.rewind()?;
            let start = Instant::now();
            let actual = if mode == 0 {
                serial(file, BLOCKS)?
            } else {
                prefetch(file, BLOCKS)?
            };
            let ms = start.elapsed().as_secs_f64() * 1000.0;
            if actual != expected {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "checksum mismatch",
                ));
            }
            if trial > 0 {
                samples[mode][trial - 1] = ms;
            }
        }
    }
    for (name, mut values) in ["serial", "prefetch"].into_iter().zip(samples) {
        println!("{name} ms {values:.3?}");
        values.sort_by(f64::total_cmp);
        println!("{name} median {:.3} ms", values[TRIALS / 2]);
    }
    Ok(())
}

fn main() -> io::Result<()> {
    let (scratch_file, mut file) = scratch()?;
    let result = run(&mut file);
    drop(file);
    drop(scratch_file);
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_order_and_cleanup() -> io::Result<()> {
        let (guard, mut file) = scratch()?;
        let path = guard.0.clone();
        let expected = generate(&mut file, 5)?;
        file.rewind()?;
        assert_eq!(serial(&mut file, 5)?, expected);
        file.rewind()?;
        assert_eq!(prefetch(&mut file, 5)?, expected);
        drop(file);
        drop(guard);
        assert!(!path.try_exists()?);
        Ok(())
    }

    #[test]
    fn truncated_input_propagates_error() {
        let data = vec![0; 3 * BLOCK - 1];
        assert_eq!(
            prefetch(&mut &data[..], 3).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
        assert_eq!(
            serial(&mut &data[..], 3).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
    }

    #[test]
    fn zero_or_single_block() -> io::Result<()> {
        let data = vec![5; BLOCK];
        assert_eq!(prefetch(&mut &data[..], 0)?, 0);
        assert_eq!(prefetch(&mut &data[..], 1)?, digest(0, &data));
        Ok(())
    }
}
