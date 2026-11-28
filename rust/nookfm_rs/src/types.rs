use pyo3::exceptions::{PyFileExistsError, PyFileNotFoundError, PyOSError, PyValueError};
use pyo3::prelude::*;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct BackendInfo {
    pub name: String,
    pub version: String,
    pub target_arch: String,
    pub features: Vec<String>,
}

#[pyclass]
#[derive(Clone, Debug, Default)]
pub struct CancelToken {
    flag: Arc<AtomicBool>,
}

#[pymethods]
impl CancelToken {
    #[new]
    pub fn new() -> Self {
        Self {
            flag: Arc::new(AtomicBool::new(false)),
        }
    }

    pub fn cancel(&self) {
        self.flag.store(true, Ordering::SeqCst);
    }

    pub fn reset(&self) {
        self.flag.store(false, Ordering::SeqCst);
    }

    pub fn is_cancelled(&self) -> bool {
        self.flag.load(Ordering::Relaxed)
    }
}

impl CancelToken {
    pub fn flag_ref(&self) -> Arc<AtomicBool> {
        Arc::clone(&self.flag)
    }
}

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct RsFileEntry {
    pub name: String,
    pub path: String,
    pub is_dir: bool,
    pub is_symlink: bool,
    pub is_hidden: bool,
    pub size: u64,
    pub modified: f64,
    pub created: f64,
    pub mode: u32,
    pub mime_type: String,
    pub category: String,
    pub symlink_target: String,
    pub permissions_str: String,
    pub is_executable: bool,
}

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct RsDesktopApp {
    pub desktop_id: String,
    pub name: String,
    pub exec_cmd: String,
    pub icon: String,
    pub mime_types: Vec<String>,
    pub terminal: bool,
    pub desktop_file: String,
}

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct RsBatchPreviewRow {
    pub source: String,
    pub destination: String,
    pub operation: String,
    pub status: String,
    pub note: String,
}

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct RsArchiveMember {
    pub name: String,
    pub size: u64,
    pub is_dir: bool,
}

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct RsTrashedItem {
    pub name: String,
    pub trash_file: String,
    pub info_file: String,
    pub original_path: String,
    pub deletion_date: String,
    pub is_dir: bool,
    pub size: u64,
}

#[pyclass(get_all)]
#[derive(Clone, Debug)]
pub struct RsSearchHit {
    pub path: String,
    pub match_type: String,
    pub line_number: usize,
    pub snippet: String,
    pub size: u64,
    pub modified: f64,
    pub is_dir: bool,
}

pub fn io_to_py(err: io::Error) -> PyErr {
    match err.kind() {
        io::ErrorKind::NotFound => PyFileNotFoundError::new_err(err.to_string()),
        io::ErrorKind::AlreadyExists => PyFileExistsError::new_err(err.to_string()),
        io::ErrorKind::InvalidInput => PyValueError::new_err(err.to_string()),
        _ => PyOSError::new_err(err.to_string()),
    }
}

pub fn format_mode_unix(mode: u32) -> String {
    let ftype = match mode & 0o170000 {
        0o040000 => 'd',
        0o120000 => 'l',
        0o060000 => 'b',
        0o020000 => 'c',
        0o010000 => 'p',
        0o140000 => 's',
        _ => '-',
    };
    let bit = |mask: u32, ch: char| -> char {
        if (mode & mask) != 0 { ch } else { '-' }
    };
    let mut s = String::with_capacity(10);
    s.push(ftype);
    s.push(bit(0o400, 'r'));
    s.push(bit(0o200, 'w'));
    s.push(if (mode & 0o4000) != 0 {
        if (mode & 0o100) != 0 { 's' } else { 'S' }
    } else {
        bit(0o100, 'x')
    });
    s.push(bit(0o040, 'r'));
    s.push(bit(0o020, 'w'));
    s.push(if (mode & 0o2000) != 0 {
        if (mode & 0o010) != 0 { 's' } else { 'S' }
    } else {
        bit(0o010, 'x')
    });
    s.push(bit(0o004, 'r'));
    s.push(bit(0o002, 'w'));
    s.push(if (mode & 0o1000) != 0 {
        if (mode & 0o001) != 0 { 't' } else { 'T' }
    } else {
        bit(0o001, 'x')
    });
    s
}

pub fn unique_destination_path(dest: &Path) -> PathBuf {
    if !dest.exists() && fs_symlink_exists(dest).is_none() {
        return dest.to_path_buf();
    }
    let parent = dest.parent().unwrap_or_else(|| Path::new("."));
    let stem = dest
        .file_stem()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_default();
    let suffix = dest
        .extension()
        .map(|e| format!(".{}", e.to_string_lossy()))
        .unwrap_or_default();
    let mut counter: usize = 1;
    loop {
        let candidate = parent.join(format!("{} ({}){}", stem, counter, suffix));
        if !candidate.exists() && fs_symlink_exists(&candidate).is_none() {
            return candidate;
        }
        counter += 1;
    }
}

pub fn fs_symlink_exists(path: &Path) -> Option<std::fs::Metadata> {
    std::fs::symlink_metadata(path).ok()
}

pub fn local_iso_timestamp_now() -> String {
    unsafe {
        let now = libc::time(std::ptr::null_mut());
        let mut tm: libc::tm = std::mem::zeroed();
        libc::localtime_r(&now, &mut tm);
        format!(
            "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}",
            tm.tm_year + 1900,
            tm.tm_mon + 1,
            tm.tm_mday,
            tm.tm_hour,
            tm.tm_min,
            tm.tm_sec
        )
    }
}
