//! Convert one user-supplied MDX to a new v1000 file.
use std::{env, error::Error, fs, io::Write, path::Path};
use wc3::model::{mdx::Write as _, ConversionIssueKind, ConversionOptions, ConversionReport, DynamicModel, V1000};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Mode { Strict, LightOnly, Lossy }

fn check_report(mode: Mode, report: &ConversionReport) -> Result<(), Box<dyn Error>> {
    for issue in &report.issues {
        if issue.kind == ConversionIssueKind::Dropped && mode == Mode::LightOnly && !issue.path.ends_with(".shadow_intensity") {
            return Err(format!("refusing loss outside shadow_intensity at {}: {}", issue.path, issue.description).into());
        }
    }
    Ok(())
}

fn run() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if args.len() == 1 && (args[0] == "--help" || args[0] == "-h") {
        println!("Usage: wc3-mdx-convert [--allow-lossy-light|--lossy] INPUT.mdx NEW-OUTPUT.mdx\nDefault is strict; NEW-OUTPUT must not exist. See README for limits.");
        return Ok(());
    }
    let (mode, files) = if args.first().is_some_and(|a| a == "--allow-lossy-light") {
        (Mode::LightOnly, &args[1..])
    } else if args.first().is_some_and(|a| a == "--lossy") {
        (Mode::Lossy, &args[1..])
    } else {
        (Mode::Strict, &args[..])
    };
    if files.len() != 2 { return Err("usage: wc3-mdx-convert [--allow-lossy-light|--lossy] INPUT.mdx NEW-OUTPUT.mdx".into()); }
    let source = Path::new(&files[0]);
    let destination = Path::new(&files[1]);
    let input = fs::read(source)?;
    let model = DynamicModel::decode_mdx(&input, 800)?;
    if model.version() != 1800 { return Err(format!("expected MDX v1800, got v{}", model.version()).into()); }
    let options = if mode == Mode::Strict { ConversionOptions::strict() } else { ConversionOptions::lossy() };
    // Lossy still rejects unknown chunks; we do not silently discard them.
    let result = model.convert::<V1000>(&options)?;
    check_report(mode, &result.report)?;
    let bytes = result.model.encode_mdx()?;
    if DynamicModel::decode_mdx(&bytes, 800)?.version() != 1000 { return Err("converted model failed validation".into()); }
    let mut options = fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)] { use std::os::unix::fs::OpenOptionsExt; options.mode(0o600); }
    let mut output = options.open(destination)?;
    if let Err(error) = output.write_all(&bytes).and_then(|_| output.sync_all()) {
        drop(output);
        let _ = fs::remove_file(destination);
        return Err(error.into());
    }
    for issue in &result.report.issues {
        eprintln!("{:?} at {}: {}", issue.kind, issue.path, issue.description);
    }
    println!("Converted v1800 to v1000: {} bytes; {} reported changes", bytes.len(), result.report.issues.len());
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("Conversion failed: {error}");
        std::process::exit(1);
    }
}
