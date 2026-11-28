use crate::types::{CancelToken, RsSearchHit};
use pyo3::prelude::*;
use regex::{Regex, RegexBuilder};
use std::collections::HashSet;
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read};
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::sync::atomic::Ordering;
use std::time::{SystemTime, UNIX_EPOCH};
use walkdir::WalkDir;

fn compile_search_regex(
    text: &str,
    use_regex: bool,
    exact_match: bool,
    case_sensitive: bool,
) -> Option<Regex> {
    let trimmed = text.trim();
    if trimmed.is_empty() {
        return None;
    }
    let pattern = if exact_match {
        format!("^{}$", regex::escape(trimmed))
    } else if use_regex {
        trimmed.to_string()
    } else {
        regex::escape(trimmed)
    };
    RegexBuilder::new(&pattern)
        .case_insensitive(!case_sensitive)
        .build()
        .or_else(|_| {
            RegexBuilder::new(&regex::escape(trimmed))
                .case_insensitive(!case_sensitive)
                .build()
        })
        .ok()
}

fn check_stat_filters(
    path: &Path,
    min_size: Option<u64>,
    max_size: Option<u64>,
    modified_within_days: Option<u64>,
) -> Option<(u64, f64, bool)> {
    let meta = fs::symlink_metadata(path).ok()?;
    let is_dir = path.is_dir();
    let size = if is_dir { 0 } else { meta.size() };
    if !is_dir {
        if let Some(min_s) = min_size {
            if size < min_s {
                return None;
            }
        }
        if let Some(max_s) = max_size {
            if size > max_s {
                return None;
            }
        }
    }
    let mtime = meta
        .modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0);

    if let Some(days) = modified_within_days {
        let now_secs = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs_f64())
            .unwrap_or(0.0);
        let cutoff = now_secs - (days as f64 * 86400.0);
        if mtime < cutoff {
            return None;
        }
    }
    Some((size, mtime, is_dir))
}

#[pyfunction]
#[pyo3(signature = (
    root_dir,
    query_text,
    use_regex = false,
    exact_match = false,
    case_sensitive = false,
    include_hidden = false,
    extensions = vec![],
    exclusions = vec![],
    min_size_bytes = None,
    max_size_bytes = None,
    modified_within_days = None,
    max_results = 400,
    cancel_token = None
))]
pub fn native_filename_search(
    py: Python<'_>,
    root_dir: &str,
    query_text: &str,
    use_regex: bool,
    exact_match: bool,
    case_sensitive: bool,
    include_hidden: bool,
    extensions: Vec<String>,
    exclusions: Vec<String>,
    min_size_bytes: Option<u64>,
    max_size_bytes: Option<u64>,
    modified_within_days: Option<u64>,
    max_results: usize,
    cancel_token: Option<&CancelToken>,
) -> (Vec<RsSearchHit>, bool) {
    let root_owned = root_dir.to_string();
    let q_owned = query_text.to_string();
    let cancel_flag = cancel_token.map(|c| c.flag_ref());

    py.allow_threads(move || {
        let matcher = compile_search_regex(&q_owned, use_regex, exact_match, case_sensitive);
        let ext_set: HashSet<String> = extensions
            .into_iter()
            .map(|e| e.trim().trim_start_matches('.').to_lowercase())
            .filter(|e| !e.is_empty())
            .collect();
        let excl_set: HashSet<String> = exclusions.into_iter().collect();

        let mut hits = Vec::new();
        let mut truncated = false;

        let walker = WalkDir::new(&root_owned).follow_links(false).into_iter().filter_entry(|e| {
            if e.depth() == 0 {
                return true;
            }
            let name = e.file_name().to_string_lossy();
            if !include_hidden && name.starts_with('.') {
                return false;
            }
            !excl_set.contains(name.as_ref())
        });

        for item in walker {
            if let Some(ref flag) = cancel_flag {
                if flag.load(Ordering::Relaxed) {
                    break;
                }
            }
            let Ok(entry) = item else {
                continue;
            };
            if entry.depth() == 0 {
                continue;
            }
            let p = entry.path();
            let name = entry.file_name().to_string_lossy();

            if !ext_set.is_empty() {
                if p.is_dir() {
                    continue;
                }
                let ext = p
                    .extension()
                    .map(|e| e.to_string_lossy().to_lowercase())
                    .unwrap_or_default();
                if !ext_set.contains(&ext) {
                    continue;
                }
            }
            if let Some(ref re) = matcher {
                if !re.is_match(&name) {
                    continue;
                }
            }
            let Some((size, modified, is_dir)) =
                check_stat_filters(p, min_size_bytes, max_size_bytes, modified_within_days)
            else {
                continue;
            };

            hits.push(RsSearchHit {
                path: p.to_string_lossy().into_owned(),
                match_type: "filename".to_string(),
                line_number: 0,
                snippet: String::new(),
                size,
                modified,
                is_dir,
            });
            if hits.len() >= max_results {
                truncated = true;
                break;
            }
        }
        (hits, truncated)
    })
}

#[pyfunction]
#[pyo3(signature = (
    root_dir,
    query_text,
    use_regex = false,
    exact_match = false,
    case_sensitive = false,
    include_hidden = false,
    extensions = vec![],
    exclusions = vec![],
    min_size_bytes = None,
    max_size_bytes = None,
    modified_within_days = None,
    max_results = 400,
    max_file_bytes = 4194304,
    cancel_token = None
))]
pub fn native_content_search(
    py: Python<'_>,
    root_dir: &str,
    query_text: &str,
    use_regex: bool,
    exact_match: bool,
    case_sensitive: bool,
    include_hidden: bool,
    extensions: Vec<String>,
    exclusions: Vec<String>,
    min_size_bytes: Option<u64>,
    max_size_bytes: Option<u64>,
    modified_within_days: Option<u64>,
    max_results: usize,
    max_file_bytes: u64,
    cancel_token: Option<&CancelToken>,
) -> (Vec<RsSearchHit>, bool) {
    let root_owned = root_dir.to_string();
    let q_owned = query_text.to_string();
    let cancel_flag = cancel_token.map(|c| c.flag_ref());

    py.allow_threads(move || {
        let Some(matcher) = compile_search_regex(&q_owned, use_regex, exact_match, case_sensitive)
        else {
            return (Vec::new(), false);
        };
        let ext_set: HashSet<String> = extensions
            .into_iter()
            .map(|e| e.trim().trim_start_matches('.').to_lowercase())
            .filter(|e| !e.is_empty())
            .collect();
        let excl_set: HashSet<String> = exclusions.into_iter().collect();

        let mut hits = Vec::new();
        let mut truncated = false;

        let walker = WalkDir::new(&root_owned).follow_links(false).into_iter().filter_entry(|e| {
            if e.depth() == 0 {
                return true;
            }
            let name = e.file_name().to_string_lossy();
            if !include_hidden && name.starts_with('.') {
                return false;
            }
            !excl_set.contains(name.as_ref())
        });

        'walk: for item in walker {
            if let Some(ref flag) = cancel_flag {
                if flag.load(Ordering::Relaxed) {
                    break;
                }
            }
            let Ok(entry) = item else {
                continue;
            };
            if entry.file_type().is_dir() {
                continue;
            }
            let p = entry.path();
            if !ext_set.is_empty() {
                let ext = p
                    .extension()
                    .map(|e| e.to_string_lossy().to_lowercase())
                    .unwrap_or_default();
                if !ext_set.contains(&ext) {
                    continue;
                }
            }
            let Some((size, modified, is_dir)) =
                check_stat_filters(p, min_size_bytes, max_size_bytes, modified_within_days)
            else {
                continue;
            };
            if is_dir || size > max_file_bytes {
                continue;
            }

            let Ok(mut sample_fh) = File::open(p) else {
                continue;
            };
            let mut head = [0u8; 512];
            let Ok(n) = sample_fh.read(&mut head) else {
                continue;
            };
            if head[..n].contains(&0u8) {
                continue;
            }
            drop(sample_fh);

            let Ok(fh) = File::open(p) else {
                continue;
            };
            let mut reader = BufReader::new(fh);
            let mut line_buf = Vec::with_capacity(512);
            let mut line_no = 0usize;
            loop {
                if let Some(ref flag) = cancel_flag {
                    if flag.load(Ordering::Relaxed) {
                        break 'walk;
                    }
                }
                line_buf.clear();
                let Ok(read_n) = reader.read_until(b'\n', &mut line_buf) else {
                    break;
                };
                if read_n == 0 {
                    break;
                }
                line_no += 1;
                let line = String::from_utf8_lossy(&line_buf);
                if matcher.is_match(&line) {
                    let trimmed: String = line.trim().chars().take(180).collect();
                    hits.push(RsSearchHit {
                        path: p.to_string_lossy().into_owned(),
                        match_type: "content".to_string(),
                        line_number: line_no,
                        snippet: trimmed,
                        size,
                        modified,
                        is_dir: false,
                    });
                    if hits.len() >= max_results {
                        truncated = true;
                        break 'walk;
                    }
                    break;
                }
            }
        }
        (hits, truncated)
    })
}
