use crate::operations::copy_recursive_blocking;
use crate::types::{io_to_py, local_iso_timestamp_now, RsTrashedItem};
use percent_encoding::{percent_decode_str, utf8_percent_encode, AsciiSet, CONTROLS};
use pyo3::prelude::*;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};

const TRASH_ENCODE_SET: &AsciiSet = &CONTROLS
    .add(b' ')
    .add(b'"')
    .add(b'#')
    .add(b'%')
    .add(b'<')
    .add(b'>')
    .add(b'?')
    .add(b'[')
    .add(b'\\')
    .add(b']')
    .add(b'^')
    .add(b'`')
    .add(b'{')
    .add(b'|')
    .add(b'}');

fn unique_trash_name(files_dir: &Path, info_dir: &Path, base_name: &str) -> String {
    let mut candidate = base_name.to_string();
    let mut counter = 1usize;
    let p = Path::new(base_name);
    let stem = p.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    let suffix = p.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default();

    while files_dir.join(&candidate).exists()
        || fs::symlink_metadata(files_dir.join(&candidate)).is_ok()
        || info_dir.join(format!("{}.trashinfo", candidate)).exists()
    {
        candidate = if suffix.is_empty() {
            format!("{}.{}", base_name, counter)
        } else {
            format!("{}.{}{}", stem, counter, suffix)
        };
        counter += 1;
    }
    candidate
}

fn move_across_mounts(src: &Path, dst: &Path) -> Result<(), std::io::Error> {
    if fs::rename(src, dst).is_ok() {
        return Ok(());
    }
    copy_recursive_blocking(src, dst, true, &None)?;
    let lstat = fs::symlink_metadata(src)?;
    if lstat.is_dir() && !lstat.file_type().is_symlink() {
        fs::remove_dir_all(src)?;
    } else {
        fs::remove_file(src)?;
    }
    Ok(())
}

#[pyfunction]
pub fn trash_move_rs(py: Python<'_>, target: &str, trash_root: &str) -> PyResult<RsTrashedItem> {
    let target_owned = target.to_string();
    let root_owned = trash_root.to_string();

    py.allow_threads(move || {
        let src = PathBuf::from(&target_owned);
        let lstat = fs::symlink_metadata(&src).map_err(io_to_py)?;
        let root = PathBuf::from(&root_owned);
        let files_dir = root.join("files");
        let info_dir = root.join("info");
        fs::create_dir_all(&files_dir).map_err(io_to_py)?;
        fs::create_dir_all(&info_dir).map_err(io_to_py)?;

        let abs_target = if lstat.file_type().is_symlink() {
            fs::canonicalize(src.parent().unwrap_or_else(|| Path::new("/")))
                .map(|p| p.join(src.file_name().unwrap_or_default()))
                .unwrap_or_else(|_| src.clone())
        } else {
            fs::canonicalize(&src).unwrap_or_else(|_| src.clone())
        };

        let base_name = src
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_else(|| "item".to_string());
        let trash_name = unique_trash_name(&files_dir, &info_dir, &base_name);
        let dest_file = files_dir.join(&trash_name);
        let info_file = info_dir.join(format!("{}.trashinfo", trash_name));
        let now_str = local_iso_timestamp_now();

        let abs_str = abs_target.to_string_lossy();
        let encoded_path = utf8_percent_encode(&abs_str, TRASH_ENCODE_SET).to_string();
        let info_content = format!("[Trash Info]\nPath={}\nDeletionDate={}\n", encoded_path, now_str);

        let mut fh = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&info_file)
            .map_err(io_to_py)?;
        fh.write_all(info_content.as_bytes()).map_err(io_to_py)?;
        drop(fh);

        if let Err(err) = move_across_mounts(&src, &dest_file) {
            let _ = fs::remove_file(&info_file);
            return Err(io_to_py(err));
        }

        let dstat = fs::symlink_metadata(&dest_file).ok();
        let is_dir = dstat
            .as_ref()
            .map(|m| m.is_dir() && !m.file_type().is_symlink())
            .unwrap_or(false);
        let size = if is_dir {
            0
        } else {
            dstat.map(|m| m.len()).unwrap_or(0)
        };

        Ok(RsTrashedItem {
            name: trash_name,
            trash_file: dest_file.to_string_lossy().into_owned(),
            info_file: info_file.to_string_lossy().into_owned(),
            original_path: abs_target.to_string_lossy().into_owned(),
            deletion_date: now_str,
            is_dir,
            size,
        })
    })
}

#[pyfunction]
pub fn trash_list_rs(py: Python<'_>, trash_root: &str) -> PyResult<Vec<RsTrashedItem>> {
    let root_owned = trash_root.to_string();
    py.allow_threads(move || {
        let root = PathBuf::from(&root_owned);
        let files_dir = root.join("files");
        let info_dir = root.join("info");
        fs::create_dir_all(&files_dir).map_err(io_to_py)?;
        fs::create_dir_all(&info_dir).map_err(io_to_py)?;

        let mut entries: Vec<_> = fs::read_dir(&files_dir)
            .map_err(io_to_py)?
            .filter_map(|r| r.ok().map(|e| e.path()))
            .collect();
        entries.sort_by(|a, b| {
            let an = a.file_name().map(|s| s.to_string_lossy().to_lowercase()).unwrap_or_default();
            let bn = b.file_name().map(|s| s.to_string_lossy().to_lowercase()).unwrap_or_default();
            an.cmp(&bn)
        });

        let mut out = Vec::with_capacity(entries.len());
        for entry in entries {
            let name = entry
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_default();
            let info_file = info_dir.join(format!("{}.trashinfo", name));
            let mut orig_path = entry.to_string_lossy().into_owned();
            let mut del_date = String::new();
            if let Ok(raw) = fs::read_to_string(&info_file) {
                for line in raw.lines() {
                    if let Some(rest) = line.strip_prefix("Path=") {
                        orig_path = percent_decode_str(rest).decode_utf8_lossy().into_owned();
                    } else if let Some(rest) = line.strip_prefix("DeletionDate=") {
                        del_date = rest.to_string();
                    }
                }
            }
            let lstat = fs::symlink_metadata(&entry).ok();
            let is_dir = lstat
                .as_ref()
                .map(|m| m.is_dir() && !m.file_type().is_symlink())
                .unwrap_or(false);
            let size = if is_dir {
                0
            } else {
                lstat.map(|m| m.len()).unwrap_or(0)
            };
            out.push(RsTrashedItem {
                name,
                trash_file: entry.to_string_lossy().into_owned(),
                info_file: info_file.to_string_lossy().into_owned(),
                original_path: orig_path,
                deletion_date: del_date,
                is_dir,
                size,
            });
        }
        Ok(out)
    })
}
