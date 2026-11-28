use crate::mime::{category_for_mime_str, detect_mime_str};
use crate::types::{format_mode_unix, io_to_py, CancelToken, RsFileEntry};
use pyo3::prelude::*;
use std::cmp::Ordering;
use std::ffi::CString;
use std::fs::{self, Metadata};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering as AtomicOrdering;
use std::time::{Duration, Instant, UNIX_EPOCH};

fn system_time_secs(t: std::io::Result<std::time::SystemTime>) -> f64 {
    match t {
        Ok(st) => st
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs_f64())
            .unwrap_or(0.0),
        Err(_) => 0.0,
    }
}

fn build_entry(path: &Path, name: String, meta: &Metadata, is_symlink: bool) -> RsFileEntry {
    let is_dir = meta.is_dir();
    let broken_link = is_symlink && !path.exists();
    let symlink_target = if is_symlink {
        fs::read_link(path)
            .map(|p| p.to_string_lossy().into_owned())
            .unwrap_or_default()
    } else {
        String::new()
    };

    let (mime_type, category) = if is_dir {
        ("inode/directory".to_string(), "folder".to_string())
    } else {
        let mime = detect_mime_str(path, false, broken_link, false);
        let suffix = path
            .extension()
            .map(|e| format!(".{}", e.to_string_lossy()))
            .unwrap_or_default();
        let cat = category_for_mime_str(&mime, &suffix);
        (mime, cat)
    };

    let mode = meta.mode();
    let is_exec = !is_dir && ((mode & 0o111) != 0);
    let size = if is_dir { 0 } else { meta.size() };
    let modified = system_time_secs(meta.modified());
    let created = match meta.created() {
        Ok(c) => system_time_secs(Ok(c)),
        Err(_) => meta.ctime() as f64,
    };

    RsFileEntry {
        is_hidden: name.starts_with('.'),
        name,
        path: path.to_string_lossy().into_owned(),
        is_dir,
        is_symlink,
        size,
        modified,
        created,
        mode,
        mime_type,
        category,
        symlink_target,
        permissions_str: format_mode_unix(mode),
        is_executable: is_exec,
    }
}

fn compare_entries(a: &RsFileEntry, b: &RsFileEntry, sort_by: &str) -> Ordering {
    match sort_by {
        "size" => a.size.cmp(&b.size),
        "modified" => a
            .modified
            .partial_cmp(&b.modified)
            .unwrap_or(Ordering::Equal),
        "type" => a
            .category
            .cmp(&b.category)
            .then_with(|| a.mime_type.cmp(&b.mime_type))
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase())),
        _ => a.name.to_lowercase().cmp(&b.name.to_lowercase()),
    }
}

#[pyfunction]
#[pyo3(signature = (
    directory,
    show_hidden = false,
    sort_by = "name",
    ascending = true,
    folders_first = true,
    follow_symlinks = false,
    max_entries = None
))]
pub fn scan_directory(
    py: Python<'_>,
    directory: &str,
    show_hidden: bool,
    sort_by: &str,
    ascending: bool,
    folders_first: bool,
    follow_symlinks: bool,
    max_entries: Option<usize>,
) -> PyResult<Vec<RsFileEntry>> {
    let dir_owned = directory.to_string();
    let sort_owned = sort_by.to_string();

    py.allow_threads(move || {
        let rd = fs::read_dir(&dir_owned).map_err(io_to_py)?;
        let mut entries: Vec<RsFileEntry> = Vec::with_capacity(128);

        for item in rd {
            let Ok(de) = item else {
                continue;
            };
            let name = de.file_name().to_string_lossy().into_owned();
            if !show_hidden && name.starts_with('.') {
                continue;
            }
            let path = de.path();
            let Ok(lstat) = fs::symlink_metadata(&path) else {
                continue;
            };
            let is_symlink = lstat.file_type().is_symlink();
            let meta = if follow_symlinks || is_symlink {
                fs::metadata(&path).unwrap_or(lstat)
            } else {
                lstat
            };
            entries.push(build_entry(&path, name, &meta, is_symlink));
            if let Some(limit) = max_entries {
                if entries.len() >= limit {
                    break;
                }
            }
        }

        if folders_first {
            let mut dirs: Vec<RsFileEntry> = Vec::new();
            let mut files: Vec<RsFileEntry> = Vec::new();
            for e in entries {
                if e.is_dir {
                    dirs.push(e);
                } else {
                    files.push(e);
                }
            }
            dirs.sort_by(|a, b| {
                let ord = compare_entries(a, b, &sort_owned);
                if ascending { ord } else { ord.reverse() }
            });
            files.sort_by(|a, b| {
                let ord = compare_entries(a, b, &sort_owned);
                if ascending { ord } else { ord.reverse() }
            });
            dirs.extend(files);
            Ok(dirs)
        } else {
            entries.sort_by(|a, b| {
                let ord = compare_entries(a, b, &sort_owned);
                if ascending { ord } else { ord.reverse() }
            });
            Ok(entries)
        }
    })
}

#[pyfunction]
#[pyo3(signature = (path, follow_symlinks = false))]
pub fn stat_entry(py: Python<'_>, path: &str, follow_symlinks: bool) -> Option<RsFileEntry> {
    let p_owned = path.to_string();
    py.allow_threads(move || {
        let p = Path::new(&p_owned);
        let lstat = fs::symlink_metadata(p).ok()?;
        let is_symlink = lstat.file_type().is_symlink();
        let meta = if (follow_symlinks || is_symlink) && p.exists() {
            fs::metadata(p).unwrap_or(lstat)
        } else {
            lstat
        };
        let name = p
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_else(|| p_owned.clone());
        Some(build_entry(p, name, &meta, is_symlink))
    })
}

#[pyfunction]
#[pyo3(signature = (folder, max_entries = None, max_seconds = None, cancel_token = None))]
pub fn calculate_folder_stats(
    py: Python<'_>,
    folder: &str,
    max_entries: Option<usize>,
    max_seconds: Option<f64>,
    cancel_token: Option<&CancelToken>,
) -> (u64, u64, u64) {
    let root = PathBuf::from(folder);
    let cancel_flag = cancel_token.map(|c| c.flag_ref());

    py.allow_threads(move || {
        let mut total_bytes: u64 = 0;
        let mut file_count: u64 = 0;
        let mut dir_count: u64 = 0;
        let mut visited: usize = 0;
        let mut stack = vec![root];
        let deadline = max_seconds.map(|s| Instant::now() + Duration::from_secs_f64(s.max(0.01)));

        'outer: while let Some(curr) = stack.pop() {
            if let Some(ref flag) = cancel_flag {
                if flag.load(AtomicOrdering::Relaxed) {
                    break;
                }
            }
            if let Some(dl) = deadline {
                if Instant::now() >= dl {
                    break;
                }
            }
            let Ok(rd) = fs::read_dir(&curr) else {
                continue;
            };
            for item in rd {
                if let Some(ref flag) = cancel_flag {
                    if flag.load(AtomicOrdering::Relaxed) {
                        break 'outer;
                    }
                }
                let Ok(de) = item else {
                    continue;
                };
                let p = de.path();
                let Ok(meta) = fs::symlink_metadata(&p) else {
                    continue;
                };
                if meta.file_type().is_symlink() {
                    continue;
                }
                if meta.is_dir() {
                    dir_count += 1;
                    stack.push(p);
                } else {
                    file_count += 1;
                    total_bytes = total_bytes.saturating_add(meta.size());
                }
                visited += 1;
                if let Some(limit) = max_entries {
                    if visited >= limit {
                        break 'outer;
                    }
                }
            }
        }
        (total_bytes, file_count, dir_count)
    })
}

#[pyfunction]
pub fn disk_usage(py: Python<'_>, path: &str) -> PyResult<(u64, u64, u64)> {
    let p_owned = path.to_string();
    py.allow_threads(move || {
        let p = Path::new(&p_owned);
        let target = if p.exists() {
            p
        } else {
            p.parent().unwrap_or_else(|| Path::new("/"))
        };
        let c_path = CString::new(target.as_os_str().as_bytes())
            .map_err(|_| pyo3::exceptions::PyValueError::new_err("Invalid path with null byte"))?;
        let mut vfs: libc::statvfs = unsafe { std::mem::zeroed() };
        let rc = unsafe { libc::statvfs(c_path.as_ptr(), &mut vfs) };
        if rc != 0 {
            return Err(io_to_py(std::io::Error::last_os_error()));
        }
        let frsize = (if vfs.f_frsize > 0 { vfs.f_frsize } else { vfs.f_bsize }) as u64;
        let total = (vfs.f_blocks as u64).saturating_mul(frsize);
        let avail = (vfs.f_bavail as u64).saturating_mul(frsize);
        let free_root = (vfs.f_bfree as u64).saturating_mul(frsize);
        let used = total.saturating_sub(free_root);
        Ok((total, used, avail))
    })
}
