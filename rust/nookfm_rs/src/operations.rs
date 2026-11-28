use crate::types::{io_to_py, unique_destination_path, CancelToken};
use md5::Md5;
use pyo3::exceptions::PyInterruptedError;
use pyo3::prelude::*;
use sha1::Sha1;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::os::unix::fs::symlink;
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;

const CHUNK_SIZE: usize = 256 * 1024;

#[pyfunction]
#[pyo3(signature = (path, algorithms = vec!["md5".to_string(), "sha1".to_string(), "sha256".to_string()], cancel_token = None))]
pub fn compute_hashes(
    py: Python<'_>,
    path: &str,
    algorithms: Vec<String>,
    cancel_token: Option<&CancelToken>,
) -> PyResult<HashMap<String, String>> {
    let p_owned = path.to_string();
    let cancel_flag = cancel_token.map(|c| c.flag_ref());

    py.allow_threads(move || {
        let mut file = File::open(&p_owned).map_err(io_to_py)?;
        let want_md5 = algorithms.iter().any(|a| a.eq_ignore_ascii_case("md5"));
        let want_sha1 = algorithms.iter().any(|a| a.eq_ignore_ascii_case("sha1"));
        let want_sha256 = algorithms.iter().any(|a| a.eq_ignore_ascii_case("sha256"));

        let mut h_md5 = want_md5.then(Md5::new);
        let mut h_sha1 = want_sha1.then(Sha1::new);
        let mut h_sha256 = want_sha256.then(Sha256::new);

        let mut buf = vec![0u8; CHUNK_SIZE];
        loop {
            if let Some(ref flag) = cancel_flag {
                if flag.load(Ordering::Relaxed) {
                    return Err(PyInterruptedError::new_err("Hashing cancelled"));
                }
            }
            let n = file.read(&mut buf).map_err(io_to_py)?;
            if n == 0 {
                break;
            }
            let slice = &buf[..n];
            if let Some(ref mut h) = h_md5 {
                h.update(slice);
            }
            if let Some(ref mut h) = h_sha1 {
                h.update(slice);
            }
            if let Some(ref mut h) = h_sha256 {
                h.update(slice);
            }
        }

        let mut out = HashMap::new();
        if let Some(h) = h_md5 {
            out.insert("md5".to_string(), hex_encode(&h.finalize()));
        }
        if let Some(h) = h_sha1 {
            out.insert("sha1".to_string(), hex_encode(&h.finalize()));
        }
        if let Some(h) = h_sha256 {
            out.insert("sha256".to_string(), hex_encode(&h.finalize()));
        }
        Ok(out)
    })
}

fn hex_encode(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        use std::fmt::Write;
        let _ = write!(&mut s, "{:02x}", b);
    }
    s
}

pub fn copy_recursive_blocking(
    src: &Path,
    dst: &Path,
    overwrite: bool,
    cancel_flag: &Option<std::sync::Arc<std::sync::atomic::AtomicBool>>,
) -> Result<(), std::io::Error> {
    let lstat = fs::symlink_metadata(src)?;
    if lstat.file_type().is_symlink() {
        let target = fs::read_link(src)?;
        if fs::symlink_metadata(dst).is_ok() {
            if overwrite {
                let _ = fs::remove_file(dst);
            } else {
                return Ok(());
            }
        }
        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent)?;
        }
        symlink(target, dst)?;
        return Ok(());
    }

    if lstat.is_dir() {
        let canonical_src = fs::canonicalize(src).unwrap_or_else(|_| src.to_path_buf());
        fs::create_dir_all(dst)?;
        if let Ok(canonical_dst) = fs::canonicalize(dst) {
            if canonical_dst == canonical_src || canonical_dst.starts_with(&canonical_src) {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::InvalidInput,
                    format!("Cannot copy folder {} into itself", src.display()),
                ));
            }
        }
        for item in fs::read_dir(src)? {
            if let Some(flag) = cancel_flag {
                if flag.load(Ordering::Relaxed) {
                    return Err(std::io::Error::new(std::io::ErrorKind::Interrupted, "Cancelled"));
                }
            }
            let de = item?;
            let child_src = de.path();
            let child_dst = dst.join(de.file_name());
            copy_recursive_blocking(&child_src, &child_dst, overwrite, cancel_flag)?;
        }
        return Ok(());
    }

    if let Some(parent) = dst.parent() {
        fs::create_dir_all(parent)?;
    }
    if fs::symlink_metadata(dst).is_ok() {
        if overwrite {
            let _ = fs::remove_file(dst);
        } else {
            return Ok(());
        }
    }
    let mut reader = File::open(src)?;
    let mut writer = File::create(dst)?;
    let mut buf = vec![0u8; CHUNK_SIZE];
    loop {
        if let Some(flag) = cancel_flag {
            if flag.load(Ordering::Relaxed) {
                drop(writer);
                let _ = fs::remove_file(dst);
                return Err(std::io::Error::new(std::io::ErrorKind::Interrupted, "Cancelled"));
            }
        }
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        writer.write_all(&buf[..n])?;
    }
    let _ = fs::set_permissions(dst, lstat.permissions());
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (src, dst, conflict_action = "rename", cancel_token = None))]
pub fn copy_item_native(
    py: Python<'_>,
    src: &str,
    dst: &str,
    conflict_action: &str,
    cancel_token: Option<&CancelToken>,
) -> PyResult<Option<String>> {
    let src_p = PathBuf::from(src);
    let dst_p = PathBuf::from(dst);
    let action = conflict_action.to_string();
    let cancel_flag = cancel_token.map(|c| c.flag_ref());

    py.allow_threads(move || {
        let mut final_dst = dst_p.clone();
        if fs::symlink_metadata(&final_dst).is_ok() {
            match action.as_str() {
                "skip" => return Ok(None),
                "rename" => final_dst = unique_destination_path(&final_dst),
                "replace" => {}
                "cancel" => {
                    return Err(PyInterruptedError::new_err("Copy cancelled at conflict"));
                }
                _ => final_dst = unique_destination_path(&final_dst),
            }
        }
        copy_recursive_blocking(&src_p, &final_dst, action == "replace", &cancel_flag)
            .map_err(io_to_py)?;
        Ok(Some(final_dst.to_string_lossy().into_owned()))
    })
}

#[pyfunction]
#[pyo3(signature = (src, dst, conflict_action = "rename", cancel_token = None))]
pub fn move_item_native(
    py: Python<'_>,
    src: &str,
    dst: &str,
    conflict_action: &str,
    cancel_token: Option<&CancelToken>,
) -> PyResult<Option<String>> {
    let src_p = PathBuf::from(src);
    let dst_p = PathBuf::from(dst);
    let action = conflict_action.to_string();
    let cancel_flag = cancel_token.map(|c| c.flag_ref());

    py.allow_threads(move || {
        if src_p == dst_p {
            return Ok(Some(dst_p.to_string_lossy().into_owned()));
        }
        let mut final_dst = dst_p.clone();
        if fs::symlink_metadata(&final_dst).is_ok() {
            match action.as_str() {
                "skip" => return Ok(None),
                "rename" => final_dst = unique_destination_path(&final_dst),
                "replace" => {
                    if final_dst.is_dir() && !fs::symlink_metadata(&final_dst).map(|m| m.file_type().is_symlink()).unwrap_or(false) {
                        fs::remove_dir_all(&final_dst).map_err(io_to_py)?;
                    } else {
                        fs::remove_file(&final_dst).map_err(io_to_py)?;
                    }
                }
                "cancel" => return Err(PyInterruptedError::new_err("Move cancelled at conflict")),
                _ => final_dst = unique_destination_path(&final_dst),
            }
        }
        if let Some(parent) = final_dst.parent() {
            fs::create_dir_all(parent).map_err(io_to_py)?;
        }
        if fs::rename(&src_p, &final_dst).is_ok() {
            return Ok(Some(final_dst.to_string_lossy().into_owned()));
        }
        copy_recursive_blocking(&src_p, &final_dst, true, &cancel_flag).map_err(io_to_py)?;
        if src_p.is_dir() && !fs::symlink_metadata(&src_p).map(|m| m.file_type().is_symlink()).unwrap_or(false) {
            fs::remove_dir_all(&src_p).map_err(io_to_py)?;
        } else {
            fs::remove_file(&src_p).map_err(io_to_py)?;
        }
        Ok(Some(final_dst.to_string_lossy().into_owned()))
    })
}

#[pyfunction]
pub fn delete_permanently_native(py: Python<'_>, targets: Vec<String>) -> PyResult<usize> {
    py.allow_threads(move || {
        let mut deleted = 0usize;
        for t in targets {
            let p = Path::new(&t);
            let Ok(lstat) = fs::symlink_metadata(p) else {
                continue;
            };
            if lstat.is_dir() && !lstat.file_type().is_symlink() {
                fs::remove_dir_all(p).map_err(io_to_py)?;
            } else {
                fs::remove_file(p).map_err(io_to_py)?;
            }
            deleted += 1;
        }
        Ok(deleted)
    })
}
