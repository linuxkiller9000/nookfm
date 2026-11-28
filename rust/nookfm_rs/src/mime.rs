use crate::types::RsDesktopApp;
use pyo3::prelude::*;
use std::collections::HashMap;
use std::fs::{self, File};
use std::io::Read;
use std::path::Path;

pub fn detect_mime_str(path: &Path, is_dir: bool, is_broken_symlink: bool, sniff_bytes: bool) -> String {
    if is_broken_symlink {
        return "inode/symlink".to_string();
    }
    if is_dir {
        return "inode/directory".to_string();
    }
    let name_lower = path
        .file_name()
        .map(|n| n.to_string_lossy().to_lowercase())
        .unwrap_or_default();

    if name_lower.ends_with(".tar.gz") || name_lower.ends_with(".tgz") {
        return "application/x-compressed-tar".to_string();
    }
    if name_lower.ends_with(".tar.xz") || name_lower.ends_with(".txz") {
        return "application/x-xz-compressed-tar".to_string();
    }
    if name_lower.ends_with(".tar.bz2") || name_lower.ends_with(".tbz2") {
        return "application/x-bzip-compressed-tar".to_string();
    }

    let ext = path
        .extension()
        .map(|e| format!(".{}", e.to_string_lossy().to_lowercase()))
        .unwrap_or_default();

    if let Some(m) = mime_for_ext(&ext) {
        return m.to_string();
    }

    if !sniff_bytes {
        return "application/octet-stream".to_string();
    }

    if let Ok(mut fh) = File::open(path) {
        let mut buf = [0u8; 512];
        if let Ok(n) = fh.read(&mut buf) {
            let head = &buf[..n];
            if head.starts_with(b"%PDF-") {
                return "application/pdf".to_string();
            }
            if head.starts_with(b"\x89PNG\r\n\x1a\n") {
                return "image/png".to_string();
            }
            if head.starts_with(b"\xff\xd8\xff") {
                return "image/jpeg".to_string();
            }
            if head.starts_with(b"GIF87a") || head.starts_with(b"GIF89a") {
                return "image/gif".to_string();
            }
            if head.len() >= 12 && head.starts_with(b"RIFF") && &head[8..12] == b"WEBP" {
                return "image/webp".to_string();
            }
            if head.starts_with(b"PK\x03\x04") {
                return "application/zip".to_string();
            }
            if !head.is_empty() && !head.contains(&0u8) {
                return "text/plain".to_string();
            }
        }
    }

    "application/octet-stream".to_string()
}

fn mime_for_ext(ext: &str) -> Option<&'static str> {
    match ext {
        ".md" | ".markdown" => Some("text/markdown"),
        ".txt" | ".log" | ".conf" | ".ini" | ".cfg" => Some("text/plain"),
        ".toml" => Some("application/toml"),
        ".yaml" | ".yml" => Some("application/yaml"),
        ".json" => Some("application/json"),
        ".xml" => Some("application/xml"),
        ".html" | ".htm" => Some("text/html"),
        ".css" => Some("text/css"),
        ".csv" => Some("text/csv"),
        ".py" => Some("text/x-python"),
        ".rs" => Some("text/x-rust"),
        ".go" => Some("text/x-go"),
        ".c" => Some("text/x-csrc"),
        ".h" => Some("text/x-chdr"),
        ".cpp" | ".cc" | ".cxx" => Some("text/x-c++src"),
        ".sh" | ".bash" | ".zsh" | ".fish" => Some("application/x-shellscript"),
        ".ts" | ".tsx" => Some("text/typescript"),
        ".js" | ".mjs" => Some("text/javascript"),
        ".jsx" => Some("text/javascript"),
        ".png" => Some("image/png"),
        ".jpg" | ".jpeg" => Some("image/jpeg"),
        ".gif" => Some("image/gif"),
        ".svg" => Some("image/svg+xml"),
        ".bmp" => Some("image/bmp"),
        ".ico" => Some("image/x-icon"),
        ".webp" => Some("image/webp"),
        ".avif" => Some("image/avif"),
        ".heic" => Some("image/heic"),
        ".heif" => Some("image/heif"),
        ".mp4" | ".m4v" => Some("video/mp4"),
        ".mkv" => Some("video/x-matroska"),
        ".webm" => Some("video/webm"),
        ".avi" => Some("video/x-msvideo"),
        ".mov" => Some("video/quicktime"),
        ".mp3" => Some("audio/mpeg"),
        ".ogg" | ".oga" => Some("audio/ogg"),
        ".opus" => Some("audio/opus"),
        ".flac" => Some("audio/flac"),
        ".wav" => Some("audio/wav"),
        ".m4a" | ".aac" => Some("audio/aac"),
        ".pdf" => Some("application/pdf"),
        ".zip" => Some("application/zip"),
        ".tar" => Some("application/x-tar"),
        ".gz" => Some("application/gzip"),
        ".7z" => Some("application/x-7z-compressed"),
        ".rar" => Some("application/vnd.rar"),
        ".xz" => Some("application/x-xz"),
        ".zst" => Some("application/zstd"),
        _ => None,
    }
}

pub fn category_for_mime_str(mime: &str, suffix: &str) -> String {
    if mime == "inode/directory" {
        return "folder".to_string();
    }
    if mime.starts_with("image/") {
        return "image".to_string();
    }
    if mime.starts_with("video/") {
        return "video".to_string();
    }
    if mime.starts_with("audio/") {
        return "audio".to_string();
    }
    if mime == "application/pdf" {
        return "pdf".to_string();
    }
    let suf = suffix.to_lowercase();
    if matches!(
        mime,
        "application/zip"
            | "application/x-tar"
            | "application/gzip"
            | "application/x-compressed-tar"
            | "application/x-xz-compressed-tar"
            | "application/x-bzip-compressed-tar"
            | "application/x-7z-compressed"
            | "application/vnd.rar"
    ) || matches!(
        suf.as_str(),
        ".zip" | ".tar" | ".gz" | ".tgz" | ".xz" | ".txz" | ".7z" | ".rar"
    ) {
        return "archive".to_string();
    }
    if mime.starts_with("text/")
        || matches!(
            mime,
            "application/json" | "application/toml" | "application/yaml" | "application/xml" | "application/x-shellscript"
        )
        || matches!(
            suf.as_str(),
            ".py" | ".js" | ".ts" | ".tsx" | ".json" | ".toml" | ".yaml" | ".yml"
                | ".sh" | ".bash" | ".zsh" | ".c" | ".cpp" | ".h" | ".rs" | ".go"
                | ".md" | ".txt" | ".conf" | ".ini"
        )
    {
        return "text".to_string();
    }
    "file".to_string()
}

#[pyfunction]
#[pyo3(signature = (path, sniff_bytes = true))]
pub fn detect_mime(py: Python<'_>, path: &str, sniff_bytes: bool) -> String {
    let p_owned = path.to_string();
    py.allow_threads(move || {
        let p = Path::new(&p_owned);
        let lstat = fs::symlink_metadata(p);
        let is_symlink = lstat.as_ref().map(|m| m.file_type().is_symlink()).unwrap_or(false);
        let broken_link = is_symlink && !p.exists();
        let is_dir = p.is_dir();
        detect_mime_str(p, is_dir, broken_link, sniff_bytes)
    })
}

#[pyfunction]
#[pyo3(signature = (mime, suffix = ""))]
pub fn category_for_mime(mime: &str, suffix: &str) -> String {
    category_for_mime_str(mime, suffix)
}

#[pyfunction]
pub fn parse_desktop_files(py: Python<'_>, search_dirs: Vec<String>) -> Vec<RsDesktopApp> {
    py.allow_threads(move || {
        let mut seen: HashMap<String, RsDesktopApp> = HashMap::new();
        for dir_str in search_dirs {
            let dir = Path::new(&dir_str);
            let Ok(rd) = fs::read_dir(dir) else {
                continue;
            };
            let mut paths: Vec<_> = rd
                .filter_map(|e| e.ok().map(|x| x.path()))
                .filter(|p| p.extension().and_then(|e| e.to_str()) == Some("desktop"))
                .collect();
            paths.sort();
            for p in paths {
                let Some(fname) = p.file_name().map(|n| n.to_string_lossy().into_owned()) else {
                    continue;
                };
                if seen.contains_key(&fname) {
                    continue;
                }
                if let Some(app) = parse_single_desktop_file(&p, &fname) {
                    seen.insert(fname, app);
                }
            }
        }
        let mut apps: Vec<RsDesktopApp> = seen.into_values().collect();
        apps.sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));
        apps
    })
}

fn parse_single_desktop_file(path: &Path, desktop_id: &str) -> Option<RsDesktopApp> {
    let content = fs::read_to_string(path).ok()?;
    let mut in_entry = false;
    let mut app_type = String::new();
    let mut no_display = false;
    let mut hidden = false;
    let mut name = String::new();
    let mut exec_cmd = String::new();
    let mut icon = String::new();
    let mut mime_raw = String::new();
    let mut terminal = false;

    for raw_line in content.lines() {
        let line = raw_line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if line.starts_with('[') && line.ends_with(']') {
            if in_entry {
                break;
            }
            in_entry = line == "[Desktop Entry]";
            continue;
        }
        if !in_entry {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            continue;
        };
        let key = k.trim();
        let val = v.trim();
        match key {
            "Type" => app_type = val.to_string(),
            "NoDisplay" => no_display = val.eq_ignore_ascii_case("true"),
            "Hidden" => hidden = val.eq_ignore_ascii_case("true"),
            "Name" => name = val.to_string(),
            "Exec" => exec_cmd = val.to_string(),
            "Icon" => icon = val.to_string(),
            "MimeType" => mime_raw = val.to_string(),
            "Terminal" => terminal = val.eq_ignore_ascii_case("true"),
            _ => {}
        }
    }

    if app_type != "Application" || no_display || hidden || name.is_empty() || exec_cmd.is_empty() {
        return None;
    }

    let mime_types: Vec<String> = mime_raw
        .split(';')
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();

    Some(RsDesktopApp {
        desktop_id: desktop_id.to_string(),
        name,
        exec_cmd,
        icon,
        mime_types,
        terminal,
        desktop_file: path.to_string_lossy().into_owned(),
    })
}
