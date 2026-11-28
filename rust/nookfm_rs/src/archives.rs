use crate::types::{io_to_py, RsArchiveMember};
use flate2::read::GzDecoder;
use flate2::write::GzEncoder;
use flate2::Compression;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Component, Path, PathBuf};
use tar::{Archive as TarArchive, Builder as TarBuilder, EntryType};
use walkdir::WalkDir;
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, ZipArchive, ZipWriter};

fn safe_member_target(dest_root: &Path, member_name: &str) -> PyResult<PathBuf> {
    if member_name.is_empty() || member_name.starts_with('/') || member_name.contains('\\') {
        return Err(PyValueError::new_err(format!(
            "Unsafe archive member path: {:?}",
            member_name
        )));
    }
    let rel = Path::new(member_name);
    for comp in rel.components() {
        match comp {
            Component::ParentDir | Component::RootDir | Component::Prefix(_) => {
                return Err(PyValueError::new_err(format!(
                    "Path traversal detected in archive member: {:?}",
                    member_name
                )));
            }
            _ => {}
        }
    }
    let joined = dest_root.join(rel);
    Ok(joined)
}

#[pyfunction]
pub fn list_archive_rs(py: Python<'_>, path: &str, fmt: &str) -> PyResult<Vec<RsArchiveMember>> {
    let p_owned = path.to_string();
    let fmt_owned = fmt.to_lowercase();

    py.allow_threads(move || {
        let p = Path::new(&p_owned);
        match fmt_owned.as_str() {
            "zip" => {
                let fh = File::open(p).map_err(io_to_py)?;
                let mut zf = ZipArchive::new(fh)
                    .map_err(|e| PyValueError::new_err(format!("Invalid zip archive: {}", e)))?;
                let mut out = Vec::with_capacity(zf.len());
                for idx in 0..zf.len() {
                    let f = zf
                        .by_index(idx)
                        .map_err(|e| PyValueError::new_err(format!("Zip entry error: {}", e)))?;
                    out.push(RsArchiveMember {
                        name: f.name().to_string(),
                        size: f.size(),
                        is_dir: f.is_dir(),
                    });
                }
                Ok(out)
            }
            "tar" | "tar.gz" | "tgz" => {
                let fh = File::open(p).map_err(io_to_py)?;
                let mut members = Vec::new();
                if fmt_owned == "tar" {
                    let mut ar = TarArchive::new(fh);
                    for entry_res in ar.entries().map_err(io_to_py)? {
                        let entry = entry_res.map_err(io_to_py)?;
                        let hdr = entry.header();
                        let name = entry.path().map_err(io_to_py)?.to_string_lossy().into_owned();
                        members.push(RsArchiveMember {
                            name,
                            size: hdr.size().unwrap_or(0),
                            is_dir: hdr.entry_type().is_dir(),
                        });
                    }
                } else {
                    let dec = GzDecoder::new(fh);
                    let mut ar = TarArchive::new(dec);
                    for entry_res in ar.entries().map_err(io_to_py)? {
                        let entry = entry_res.map_err(io_to_py)?;
                        let hdr = entry.header();
                        let name = entry.path().map_err(io_to_py)?.to_string_lossy().into_owned();
                        members.push(RsArchiveMember {
                            name,
                            size: hdr.size().unwrap_or(0),
                            is_dir: hdr.entry_type().is_dir(),
                        });
                    }
                }
                Ok(members)
            }
            _ => Err(PyValueError::new_err(format!(
                "Native Rust archive reader only handles zip/tar/tar.gz (got {})",
                fmt_owned
            ))),
        }
    })
}

#[pyfunction]
#[pyo3(signature = (archive_path, destination, fmt, max_files = 50000, max_bytes = 4294967296))]
pub fn extract_archive_rs(
    py: Python<'_>,
    archive_path: &str,
    destination: &str,
    fmt: &str,
    max_files: usize,
    max_bytes: u64,
) -> PyResult<String> {
    let arch_owned = archive_path.to_string();
    let dst_owned = destination.to_string();
    let fmt_owned = fmt.to_lowercase();

    py.allow_threads(move || {
        let dest = PathBuf::from(&dst_owned);
        fs::create_dir_all(&dest).map_err(io_to_py)?;
        let dest_root = fs::canonicalize(&dest).map_err(io_to_py)?;

        match fmt_owned.as_str() {
            "zip" => {
                let fh = File::open(&arch_owned).map_err(io_to_py)?;
                let mut zf = ZipArchive::new(fh)
                    .map_err(|e| PyValueError::new_err(format!("Invalid zip archive: {}", e)))?;
                if zf.len() > max_files {
                    return Err(PyValueError::new_err(format!(
                        "Archive contains too many entries ({} > {})",
                        zf.len(),
                        max_files
                    )));
                }
                let mut accumulated: u64 = 0;
                for idx in 0..zf.len() {
                    let mut entry = zf
                        .by_index(idx)
                        .map_err(|e| PyValueError::new_err(format!("Zip entry error: {}", e)))?;
                    if let Some(mode) = entry.unix_mode() {
                        if (mode & 0o170000) == 0o120000 {
                            return Err(PyValueError::new_err(format!(
                                "Symlink entry blocked for safety: {}",
                                entry.name()
                            )));
                        }
                    }
                    let target = safe_member_target(&dest_root, entry.name())?;
                    if entry.is_dir() {
                        fs::create_dir_all(&target).map_err(io_to_py)?;
                    } else {
                        if let Some(parent) = target.parent() {
                            fs::create_dir_all(parent).map_err(io_to_py)?;
                        }
                        let mut out_f = File::create(&target).map_err(io_to_py)?;
                        let mut buf = [0u8; 65536];
                        loop {
                            let n = entry.read(&mut buf).map_err(io_to_py)?;
                            if n == 0 {
                                break;
                            }
                            accumulated = accumulated.saturating_add(n as u64);
                            if accumulated > max_bytes {
                                return Err(PyValueError::new_err(
                                    "Archive bomb detected while extracting",
                                ));
                            }
                            out_f.write_all(&buf[..n]).map_err(io_to_py)?;
                        }
                    }
                }
                Ok(dest.to_string_lossy().into_owned())
            }
            "tar" | "tar.gz" | "tgz" => {
                let fh = File::open(&arch_owned).map_err(io_to_py)?;
                let extract_stream = |mut ar: TarArchive<Box<dyn Read>>| -> PyResult<()> {
                    let mut count = 0usize;
                    let mut accumulated = 0u64;
                    for entry_res in ar.entries().map_err(io_to_py)? {
                        count += 1;
                        if count > max_files {
                            return Err(PyValueError::new_err(format!(
                                "Archive contains too many entries (> {})",
                                max_files
                            )));
                        }
                        let mut entry = entry_res.map_err(io_to_py)?;
                        let etype = entry.header().entry_type();
                        let name = entry.path().map_err(io_to_py)?.to_string_lossy().into_owned();
                        if matches!(
                            etype,
                            EntryType::Symlink
                                | EntryType::Link
                                | EntryType::Char
                                | EntryType::Block
                                | EntryType::Fifo
                        ) {
                            return Err(PyValueError::new_err(format!(
                                "Unsafe special/link entry blocked: {}",
                                name
                            )));
                        }
                        let target = safe_member_target(&dest_root, &name)?;
                        if etype.is_dir() {
                            fs::create_dir_all(&target).map_err(io_to_py)?;
                        } else if etype.is_file() {
                            if let Some(parent) = target.parent() {
                                fs::create_dir_all(parent).map_err(io_to_py)?;
                            }
                            let mode = entry.header().mode().unwrap_or(0o644) & 0o777;
                            let mut out_f = File::create(&target).map_err(io_to_py)?;
                            let mut buf = [0u8; 65536];
                            loop {
                                let n = entry.read(&mut buf).map_err(io_to_py)?;
                                if n == 0 {
                                    break;
                                }
                                accumulated = accumulated.saturating_add(n as u64);
                                if accumulated > max_bytes {
                                    return Err(PyValueError::new_err(
                                        "Archive bomb detected while extracting",
                                    ));
                                }
                                out_f.write_all(&buf[..n]).map_err(io_to_py)?;
                            }
                            let _ = fs::set_permissions(&target, fs::Permissions::from_mode(mode));
                        }
                    }
                    Ok(())
                };
                if fmt_owned == "tar" {
                    extract_stream(TarArchive::new(Box::new(fh)))?;
                } else {
                    extract_stream(TarArchive::new(Box::new(GzDecoder::new(fh))))?;
                }
                Ok(dest.to_string_lossy().into_owned())
            }
            _ => Err(PyValueError::new_err(format!(
                "Native Rust extractor handles zip/tar/tar.gz (got {})",
                fmt_owned
            ))),
        }
    })
}

#[pyfunction]
pub fn create_archive_rs(
    py: Python<'_>,
    sources: Vec<String>,
    output_path: &str,
    fmt: &str,
) -> PyResult<String> {
    let out_owned = output_path.to_string();
    let fmt_owned = fmt.to_lowercase().trim_start_matches('.').to_string();

    py.allow_threads(move || {
        let out_p = PathBuf::from(&out_owned);
        if let Some(parent) = out_p.parent() {
            fs::create_dir_all(parent).map_err(io_to_py)?;
        }
        let tmp_name = format!(
            ".tmp_{}_{}",
            std::process::id(),
            out_p
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_else(|| "archive".to_string())
        );
        let tmp_p = out_p.with_file_name(tmp_name);

        let result: Result<(), io::Error> = (|| {
            match fmt_owned.as_str() {
                "zip" => {
                    let fh = File::create(&tmp_p)?;
                    let mut zf = ZipWriter::new(fh);
                    let opts = SimpleFileOptions::default()
                        .compression_method(CompressionMethod::Deflated);
                    for src_s in &sources {
                        let src = Path::new(src_s);
                        let base = src.parent().unwrap_or_else(|| Path::new("/"));
                        for entry_res in WalkDir::new(src).follow_links(false) {
                            let Ok(entry) = entry_res else {
                                continue;
                            };
                            if entry.path_is_symlink() {
                                continue;
                            }
                            let p = entry.path();
                            let rel = p.strip_prefix(base).unwrap_or(p);
                            let rel_str = rel.to_string_lossy();
                            if p.is_dir() {
                                zf.add_directory(format!("{}/", rel_str.trim_end_matches('/')), opts)
                                    .map_err(|e| io::Error::new(io::ErrorKind::Other, e.to_string()))?;
                            } else {
                                zf.start_file(rel_str.as_ref(), opts)
                                    .map_err(|e| io::Error::new(io::ErrorKind::Other, e.to_string()))?;
                                let mut f_in = File::open(p)?;
                                io::copy(&mut f_in, &mut zf)?;
                            }
                        }
                    }
                    zf.finish()
                        .map_err(|e| io::Error::new(io::ErrorKind::Other, e.to_string()))?;
                }
                "tar" | "tar.gz" | "tgz" => {
                    let fh = File::create(&tmp_p)?;
                    let pack_into = |builder: &mut TarBuilder<Box<dyn Write>>| -> io::Result<()> {
                        for src_s in &sources {
                            let src = Path::new(src_s);
                            let base = src.parent().unwrap_or_else(|| Path::new("/"));
                            for entry_res in WalkDir::new(src).follow_links(false) {
                                let Ok(entry) = entry_res else {
                                    continue;
                                };
                                if entry.path_is_symlink() {
                                    continue;
                                }
                                let p = entry.path();
                                let rel = p.strip_prefix(base).unwrap_or(p);
                                builder.append_path_with_name(p, rel)?;
                            }
                        }
                        builder.finish()?;
                        Ok(())
                    };
                    if fmt_owned == "tar" {
                        let mut b: TarBuilder<Box<dyn Write>> = TarBuilder::new(Box::new(fh));
                        pack_into(&mut b)?;
                    } else {
                        let enc = GzEncoder::new(fh, Compression::default());
                        let mut b: TarBuilder<Box<dyn Write>> = TarBuilder::new(Box::new(enc));
                        pack_into(&mut b)?;
                    }
                }
                _ => {
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidInput,
                        format!("Unsupported native archive format: {}", fmt_owned),
                    ));
                }
            }
            fs::rename(&tmp_p, &out_p)?;
            Ok(())
        })();

        if let Err(err) = result {
            let _ = fs::remove_file(&tmp_p);
            return Err(io_to_py(err));
        }
        Ok(out_p.to_string_lossy().into_owned())
    })
}
