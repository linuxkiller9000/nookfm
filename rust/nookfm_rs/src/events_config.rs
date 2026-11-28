use crate::types::io_to_py;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use serde_json::Value;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

fn deep_merge_value(base: &mut Value, override_val: &Value) {
    match (base, override_val) {
        (Value::Object(base_map), Value::Object(ov_map)) => {
            for (k, v) in ov_map {
                match base_map.get_mut(k) {
                    Some(existing) if existing.is_object() && v.is_object() => {
                        deep_merge_value(existing, v);
                    }
                    _ => {
                        base_map.insert(k.clone(), v.clone());
                    }
                }
            }
        }
        (base_slot, ov) => {
            *base_slot = ov.clone();
        }
    }
}

#[pyfunction]
pub fn atomic_write_text(py: Python<'_>, target_path: &str, content: &str) -> PyResult<()> {
    let target_owned = target_path.to_string();
    let content_owned = content.to_string();

    py.allow_threads(move || {
        let target = Path::new(&target_owned);
        let parent = target.parent().unwrap_or_else(|| Path::new("."));
        fs::create_dir_all(parent).map_err(io_to_py)?;
        let tmp_name = format!(
            ".tmp_{}_{}",
            std::process::id(),
            target
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_else(|| "file".to_string())
        );
        let tmp = parent.join(tmp_name);
        let mut fh = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .open(&tmp)
            .map_err(io_to_py)?;
        fh.write_all(content_owned.as_bytes()).map_err(io_to_py)?;
        let _ = fh.sync_all();
        drop(fh);
        if let Err(err) = fs::rename(&tmp, target) {
            let _ = fs::remove_file(&tmp);
            return Err(io_to_py(err));
        }
        Ok(())
    })
}

#[pyfunction]
pub fn merge_json_configs(base_json: &str, override_json: &str) -> PyResult<String> {
    let mut base: Value = serde_json::from_str(base_json)
        .map_err(|e| PyValueError::new_err(format!("Invalid base JSON: {}", e)))?;
    let ov: Value = serde_json::from_str(override_json)
        .map_err(|e| PyValueError::new_err(format!("Invalid override JSON: {}", e)))?;
    deep_merge_value(&mut base, &ov);
    serde_json::to_string_pretty(&base)
        .map(|s| format!("{}\n", s))
        .map_err(|e| PyValueError::new_err(e.to_string()))
}
