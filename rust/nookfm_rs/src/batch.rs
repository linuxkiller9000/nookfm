use crate::types::{io_to_py, unique_destination_path, RsBatchPreviewRow};
use pyo3::exceptions::PyFileExistsError;
use pyo3::prelude::*;
use regex::Regex;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};

fn transform_case(text: &str, mode: &str) -> String {
    match mode {
        "lower" => text.to_lowercase(),
        "upper" => text.to_uppercase(),
        "title" => {
            let mut out = String::with_capacity(text.len());
            let mut cap_next = true;
            for ch in text.chars() {
                if ch.is_alphanumeric() {
                    if cap_next {
                        for uc in ch.to_uppercase() {
                            out.push(uc);
                        }
                        cap_next = false;
                    } else {
                        for lc in ch.to_lowercase() {
                            out.push(lc);
                        }
                    }
                } else {
                    out.push(ch);
                    cap_next = true;
                }
            }
            out
        }
        "snake" => {
            let ws_re = Regex::new(r"[\s\-]+").unwrap();
            let camel_re = Regex::new(r"([a-z0-9])([A-Z])").unwrap();
            let under_re = Regex::new(r"_+").unwrap();
            let step1 = ws_re.replace_all(text.trim(), "_");
            let step2 = camel_re.replace_all(&step1, "${1}_${2}");
            under_re.replace_all(&step2, "_").to_lowercase()
        }
        _ => text.to_string(),
    }
}

#[pyfunction]
#[pyo3(signature = (
    path,
    index,
    find_text = "",
    replace_text = "",
    use_regex = false,
    prefix = "",
    suffix = "",
    case_mode = "keep",
    add_numbering = false,
    zero_pad = 3,
    include_extension = false
))]
pub fn apply_rename_rule_rs(
    path: &str,
    index: usize,
    find_text: &str,
    replace_text: &str,
    use_regex: bool,
    prefix: &str,
    suffix: &str,
    case_mode: &str,
    add_numbering: bool,
    zero_pad: usize,
    include_extension: bool,
) -> String {
    let p = Path::new(path);
    let orig_name = p
        .file_name()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| path.to_string());
    let is_dir = p.is_dir();

    let (mut stem, ext) = if is_dir || include_extension {
        (orig_name.clone(), String::new())
    } else {
        let s = p
            .file_stem()
            .map(|x| x.to_string_lossy().into_owned())
            .unwrap_or_else(|| orig_name.clone());
        let e = p
            .extension()
            .map(|x| format!(".{}", x.to_string_lossy()))
            .unwrap_or_default();
        (s, e)
    };

    if !find_text.is_empty() {
        if use_regex {
            if let Ok(re) = Regex::new(find_text) {
                stem = re.replace_all(&stem, replace_text).into_owned();
            }
        } else {
            stem = stem.replace(find_text, replace_text);
        }
    }

    stem = transform_case(&stem, case_mode);
    let mut new_stem = format!("{}{}{}", prefix, stem, suffix);
    if add_numbering {
        let pad = zero_pad.clamp(1, 8);
        new_stem = format!("{}_{:0width$}", new_stem, index, width = pad);
    }

    let candidate = format!("{}{}", new_stem, ext).trim().to_string();
    if candidate.is_empty() {
        orig_name
    } else {
        candidate
    }
}

fn unique_reserved(dest: &Path, reserved: &HashSet<PathBuf>) -> PathBuf {
    let exists_fs = dest.exists() || fs::symlink_metadata(dest).is_ok();
    if !reserved.contains(dest) && !exists_fs {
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
    let mut counter = 1usize;
    loop {
        let cand = parent.join(format!("{} ({}){}", stem, counter, suffix));
        let cand_exists = cand.exists() || fs::symlink_metadata(&cand).is_ok();
        if !reserved.contains(&cand) && !cand_exists {
            return cand;
        }
        counter += 1;
    }
}

#[pyfunction]
#[pyo3(signature = (
    paths,
    find_text = "",
    replace_text = "",
    use_regex = false,
    prefix = "",
    suffix = "",
    case_mode = "keep",
    add_numbering = false,
    start_number = 1,
    zero_pad = 3,
    include_extension = false,
    conflict_action = "rename"
))]
pub fn plan_batch_rename_rs(
    paths: Vec<String>,
    find_text: &str,
    replace_text: &str,
    use_regex: bool,
    prefix: &str,
    suffix: &str,
    case_mode: &str,
    add_numbering: bool,
    start_number: usize,
    zero_pad: usize,
    include_extension: bool,
    conflict_action: &str,
) -> Vec<RsBatchPreviewRow> {
    let mut planned: Vec<(PathBuf, PathBuf)> = Vec::with_capacity(paths.len());
    let mut counts: HashMap<PathBuf, usize> = HashMap::new();
    let mut src_set: HashSet<PathBuf> = HashSet::new();

    for (offset, src_str) in paths.iter().enumerate() {
        let src = PathBuf::from(src_str);
        src_set.insert(src.clone());
        let new_name = apply_rename_rule_rs(
            src_str,
            start_number + offset,
            find_text,
            replace_text,
            use_regex,
            prefix,
            suffix,
            case_mode,
            add_numbering,
            zero_pad,
            include_extension,
        );
        let parent = src.parent().unwrap_or_else(|| Path::new("."));
        let dst = parent.join(new_name);
        *counts.entry(dst.clone()).or_insert(0) += 1;
        planned.push((src, dst));
    }

    let mut rows: Vec<RsBatchPreviewRow> = Vec::with_capacity(planned.len());
    let mut reserved: HashSet<PathBuf> = HashSet::new();

    for (src, dst) in planned {
        let dst_name = dst.file_name().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
        if dst_name.contains('/') || dst_name == "." || dst_name == ".." {
            rows.push(RsBatchPreviewRow {
                source: src.to_string_lossy().into_owned(),
                destination: dst.to_string_lossy().into_owned(),
                operation: "rename".to_string(),
                status: "error".to_string(),
                note: "Invalid filename".to_string(),
            });
            continue;
        }
        if dst == src {
            reserved.insert(dst.clone());
            rows.push(RsBatchPreviewRow {
                source: src.to_string_lossy().into_owned(),
                destination: dst.to_string_lossy().into_owned(),
                operation: "rename".to_string(),
                status: "unchanged".to_string(),
                note: "Unchanged".to_string(),
            });
            continue;
        }

        let dup_in_batch = counts.get(&dst).copied().unwrap_or(0) > 1 || reserved.contains(&dst);
        let exists_outside = (dst.exists() || fs::symlink_metadata(&dst).is_ok()) && !src_set.contains(&dst);

        if dup_in_batch || exists_outside {
            if conflict_action == "skip" {
                rows.push(RsBatchPreviewRow {
                    source: src.to_string_lossy().into_owned(),
                    destination: dst.to_string_lossy().into_owned(),
                    operation: "rename".to_string(),
                    status: "skip".to_string(),
                    note: "Skipped (name exists)".to_string(),
                });
                continue;
            }
            if conflict_action == "rename" {
                let final_dst = unique_reserved(&dst, &reserved);
                reserved.insert(final_dst.clone());
                rows.push(RsBatchPreviewRow {
                    source: src.to_string_lossy().into_owned(),
                    destination: final_dst.to_string_lossy().into_owned(),
                    operation: "rename".to_string(),
                    status: "ok".to_string(),
                    note: "Auto-numbered on conflict".to_string(),
                });
                continue;
            }
            rows.push(RsBatchPreviewRow {
                source: src.to_string_lossy().into_owned(),
                destination: dst.to_string_lossy().into_owned(),
                operation: "rename".to_string(),
                status: "conflict".to_string(),
                note: "Target name collision".to_string(),
            });
            continue;
        }

        reserved.insert(dst.clone());
        rows.push(RsBatchPreviewRow {
            source: src.to_string_lossy().into_owned(),
            destination: dst.to_string_lossy().into_owned(),
            operation: "rename".to_string(),
            status: "ok".to_string(),
            note: "Ready".to_string(),
        });
    }

    rows
}

#[pyfunction]
#[pyo3(signature = (paths, dest_dir, operation, conflict_action = "rename"))]
pub fn plan_batch_transfer_rs(
    paths: Vec<String>,
    dest_dir: &str,
    operation: &str,
    conflict_action: &str,
) -> Vec<RsBatchPreviewRow> {
    let dest_root = PathBuf::from(dest_dir);
    let mut reserved: HashSet<PathBuf> = HashSet::new();
    let mut rows: Vec<RsBatchPreviewRow> = Vec::with_capacity(paths.len());

    for src_str in paths {
        let src = PathBuf::from(&src_str);
        let name = src.file_name().map(|s| s.to_os_string()).unwrap_or_default();
        let candidate = dest_root.join(&name);

        if !src.exists() && fs::symlink_metadata(&src).is_err() {
            rows.push(RsBatchPreviewRow {
                source: src_str,
                destination: candidate.to_string_lossy().into_owned(),
                operation: operation.to_string(),
                status: "error".to_string(),
                note: "Source missing".to_string(),
            });
            continue;
        }

        if src.is_dir() {
            if let Ok(src_res) = fs::canonicalize(&src) {
                let dst_res = fs::canonicalize(&dest_root).unwrap_or_else(|_| dest_root.clone());
                if dst_res == src_res || dst_res.starts_with(&src_res) {
                    rows.push(RsBatchPreviewRow {
                        source: src_str,
                        destination: candidate.to_string_lossy().into_owned(),
                        operation: operation.to_string(),
                        status: "error".to_string(),
                        note: "Cannot place folder inside itself".to_string(),
                    });
                    continue;
                }
            }
        }

        if candidate == src && operation == "move" {
            rows.push(RsBatchPreviewRow {
                source: src_str,
                destination: candidate.to_string_lossy().into_owned(),
                operation: operation.to_string(),
                status: "unchanged".to_string(),
                note: "Already in destination".to_string(),
            });
            continue;
        }

        let exists_conflict = reserved.contains(&candidate)
            || candidate.exists()
            || fs::symlink_metadata(&candidate).is_ok();

        if exists_conflict {
            if conflict_action == "skip" {
                rows.push(RsBatchPreviewRow {
                    source: src_str,
                    destination: candidate.to_string_lossy().into_owned(),
                    operation: operation.to_string(),
                    status: "skip".to_string(),
                    note: "Skipped (exists)".to_string(),
                });
                continue;
            }
            if conflict_action == "rename" {
                let final_dst = unique_reserved(&candidate, &reserved);
                reserved.insert(final_dst.clone());
                rows.push(RsBatchPreviewRow {
                    source: src_str,
                    destination: final_dst.to_string_lossy().into_owned(),
                    operation: operation.to_string(),
                    status: "ok".to_string(),
                    note: "Auto-renamed".to_string(),
                });
                continue;
            }
            if conflict_action == "replace" && operation != "symlink" {
                reserved.insert(candidate.clone());
                rows.push(RsBatchPreviewRow {
                    source: src_str,
                    destination: candidate.to_string_lossy().into_owned(),
                    operation: operation.to_string(),
                    status: "ok".to_string(),
                    note: "Will replace existing".to_string(),
                });
                continue;
            }
            rows.push(RsBatchPreviewRow {
                source: src_str,
                destination: candidate.to_string_lossy().into_owned(),
                operation: operation.to_string(),
                status: "conflict".to_string(),
                note: "Destination exists".to_string(),
            });
            continue;
        }

        reserved.insert(candidate.clone());
        rows.push(RsBatchPreviewRow {
            source: src_str,
            destination: candidate.to_string_lossy().into_owned(),
            operation: operation.to_string(),
            status: "ok".to_string(),
            note: "Ready".to_string(),
        });
    }

    rows
}

#[pyfunction]
#[pyo3(signature = (
    paths,
    find_text = "",
    replace_text = "",
    use_regex = false,
    prefix = "",
    suffix = "",
    case_mode = "keep",
    add_numbering = false,
    start_number = 1,
    zero_pad = 3,
    include_extension = false,
    conflict_action = "rename"
))]
pub fn execute_batch_rename_rs(
    paths: Vec<String>,
    find_text: &str,
    replace_text: &str,
    use_regex: bool,
    prefix: &str,
    suffix: &str,
    case_mode: &str,
    add_numbering: bool,
    start_number: usize,
    zero_pad: usize,
    include_extension: bool,
    conflict_action: &str,
) -> PyResult<Vec<(String, String)>> {
    let rows = plan_batch_rename_rs(
        paths,
        find_text,
        replace_text,
        use_regex,
        prefix,
        suffix,
        case_mode,
        add_numbering,
        start_number,
        zero_pad,
        include_extension,
        conflict_action,
    );

    if let Some(err) = rows.iter().find(|r| r.status == "error" || r.status == "conflict") {
        let name = Path::new(&err.source)
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_else(|| err.source.clone());
        return Err(PyFileExistsError::new_err(format!("{}: {}", name, err.note)));
    }

    let active: Vec<(PathBuf, PathBuf)> = rows
        .into_iter()
        .filter(|r| r.status == "ok" && r.source != r.destination)
        .map(|r| (PathBuf::from(r.source), PathBuf::from(r.destination)))
        .collect();

    if active.is_empty() {
        return Ok(Vec::new());
    }

    let src_set: HashSet<PathBuf> = active.iter().map(|(s, _)| s.clone()).collect();
    let needs_staging = active.iter().any(|(_, dst)| src_set.contains(dst));

    let mut results = Vec::with_capacity(active.len());
    if !needs_staging {
        for (src, dst) in active {
            fs::rename(&src, &dst).map_err(io_to_py)?;
            results.push((
                src.to_string_lossy().into_owned(),
                dst.to_string_lossy().into_owned(),
            ));
        }
        return Ok(results);
    }

    let mut staged: Vec<(PathBuf, PathBuf, PathBuf)> = Vec::with_capacity(active.len());
    for (idx, (src, dst)) in active.into_iter().enumerate() {
        let name = src.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        let parent = src.parent().unwrap_or_else(|| Path::new("."));
        let tmp = unique_destination_path(&parent.join(format!(".nook_batch_tmp_{}_{}", idx, name)));
        fs::rename(&src, &tmp).map_err(io_to_py)?;
        staged.push((src, tmp, dst));
    }
    for (orig, tmp, dst) in staged {
        fs::rename(&tmp, &dst).map_err(io_to_py)?;
        results.push((
            orig.to_string_lossy().into_owned(),
            dst.to_string_lossy().into_owned(),
        ));
    }
    Ok(results)
}
