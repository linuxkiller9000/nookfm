mod archives;
mod batch;
mod browser;
mod events_config;
mod mime;
mod operations;
mod previews;
mod search;
mod trash;
mod types;

use pyo3::prelude::*;
use types::{
    BackendInfo, CancelToken, RsArchiveMember, RsBatchPreviewRow, RsDesktopApp, RsFileEntry,
    RsSearchHit, RsTrashedItem,
};

#[pyfunction]
pub fn backend_info() -> BackendInfo {
    BackendInfo {
        name: "nookfm_rs".to_string(),
        version: env!("CARGO_PKG_VERSION").to_string(),
        target_arch: std::env::consts::ARCH.to_string(),
        features: vec![
            "directory-scan".to_string(),
            "folder-stats".to_string(),
            "batch-planner".to_string(),
            "gil-free-hashing".to_string(),
            "native-search".to_string(),
            "zip-tar-archives".to_string(),
            "xdg-trash".to_string(),
            "mime-desktop-scanner".to_string(),
            "image-header-parser".to_string(),
            "atomic-config-io".to_string(),
        ],
    }
}

#[pymodule]
fn _nookfm_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<BackendInfo>()?;
    m.add_class::<CancelToken>()?;
    m.add_class::<RsFileEntry>()?;
    m.add_class::<RsDesktopApp>()?;
    m.add_class::<RsBatchPreviewRow>()?;
    m.add_class::<RsArchiveMember>()?;
    m.add_class::<RsTrashedItem>()?;
    m.add_class::<RsSearchHit>()?;

    m.add_function(wrap_pyfunction!(backend_info, m)?)?;
    m.add_function(wrap_pyfunction!(browser::scan_directory, m)?)?;
    m.add_function(wrap_pyfunction!(browser::stat_entry, m)?)?;
    m.add_function(wrap_pyfunction!(browser::calculate_folder_stats, m)?)?;
    m.add_function(wrap_pyfunction!(browser::disk_usage, m)?)?;

    m.add_function(wrap_pyfunction!(mime::detect_mime, m)?)?;
    m.add_function(wrap_pyfunction!(mime::category_for_mime, m)?)?;
    m.add_function(wrap_pyfunction!(mime::parse_desktop_files, m)?)?;

    m.add_function(wrap_pyfunction!(operations::compute_hashes, m)?)?;
    m.add_function(wrap_pyfunction!(operations::copy_item_native, m)?)?;
    m.add_function(wrap_pyfunction!(operations::move_item_native, m)?)?;
    m.add_function(wrap_pyfunction!(operations::delete_permanently_native, m)?)?;

    m.add_function(wrap_pyfunction!(batch::apply_rename_rule_rs, m)?)?;
    m.add_function(wrap_pyfunction!(batch::plan_batch_rename_rs, m)?)?;
    m.add_function(wrap_pyfunction!(batch::plan_batch_transfer_rs, m)?)?;
    m.add_function(wrap_pyfunction!(batch::execute_batch_rename_rs, m)?)?;

    m.add_function(wrap_pyfunction!(archives::list_archive_rs, m)?)?;
    m.add_function(wrap_pyfunction!(archives::extract_archive_rs, m)?)?;
    m.add_function(wrap_pyfunction!(archives::create_archive_rs, m)?)?;

    m.add_function(wrap_pyfunction!(trash::trash_move_rs, m)?)?;
    m.add_function(wrap_pyfunction!(trash::trash_list_rs, m)?)?;

    m.add_function(wrap_pyfunction!(search::native_filename_search, m)?)?;
    m.add_function(wrap_pyfunction!(search::native_content_search, m)?)?;

    m.add_function(wrap_pyfunction!(previews::inspect_image_header, m)?)?;
    m.add_function(wrap_pyfunction!(previews::read_text_preview_rs, m)?)?;

    m.add_function(wrap_pyfunction!(events_config::atomic_write_text, m)?)?;
    m.add_function(wrap_pyfunction!(events_config::merge_json_configs, m)?)?;
    Ok(())
}
