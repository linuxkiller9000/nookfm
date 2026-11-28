use pyo3::prelude::*;
use std::collections::HashMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

#[pyfunction]
pub fn inspect_image_header(py: Python<'_>, path: &str) -> HashMap<String, String> {
    let p_owned = path.to_string();
    py.allow_threads(move || {
        let mut info = HashMap::new();
        let p = Path::new(&p_owned);
        let Ok(mut fh) = File::open(p) else {
            return info;
        };
        let mut head = [0u8; 32];
        let Ok(n) = fh.read(&mut head) else {
            return info;
        };
        let buf = &head[..n];

        // PNG
        if buf.len() >= 24 && buf.starts_with(b"\x89PNG\r\n\x1a\n") {
            let w = u32::from_be_bytes([buf[16], buf[17], buf[18], buf[19]]);
            let h = u32::from_be_bytes([buf[20], buf[21], buf[22], buf[23]]);
            info.insert("width".into(), w.to_string());
            info.insert("height".into(), h.to_string());
            info.insert("format".into(), "PNG".into());
            return info;
        }

        // GIF
        if buf.len() >= 10 && (buf.starts_with(b"GIF87a") || buf.starts_with(b"GIF89a")) {
            let w = u16::from_le_bytes([buf[6], buf[7]]);
            let h = u16::from_le_bytes([buf[8], buf[9]]);
            info.insert("width".into(), w.to_string());
            info.insert("height".into(), h.to_string());
            info.insert("format".into(), "GIF".into());
            info.insert("animated_hint".into(), "1".into());
            return info;
        }

        // WebP (VP8 / VP8L / VP8X)
        if buf.len() >= 30 && buf.starts_with(b"RIFF") && &buf[8..12] == b"WEBP" {
            info.insert("format".into(), "WEBP".into());
            if &buf[12..16] == b"VP8X" {
                let w = 1 + (buf[24] as u32 | ((buf[25] as u32) << 8) | ((buf[26] as u32) << 16));
                let h = 1 + (buf[27] as u32 | ((buf[28] as u32) << 8) | ((buf[29] as u32) << 16));
                info.insert("width".into(), w.to_string());
                info.insert("height".into(), h.to_string());
                return info;
            }
        }

        // JPEG SOF parsing
        if buf.len() >= 2 && buf.starts_with(b"\xff\xd8") {
            if fh.seek(SeekFrom::Start(2)).is_ok() {
                loop {
                    let mut marker_bytes = [0u8; 2];
                    if fh.read_exact(&mut marker_bytes).is_err() {
                        break;
                    }
                    while marker_bytes[0] == 0xFF && marker_bytes[1] == 0xFF {
                        let mut nxt = [0u8; 1];
                        if fh.read_exact(&mut nxt).is_err() {
                            return info;
                        }
                        marker_bytes = [0xFF, nxt[0]];
                    }
                    if marker_bytes[0] != 0xFF {
                        break;
                    }
                    let marker = marker_bytes[1];
                    if matches!(marker, 0xD8 | 0xD9 | 0x01) || (0xD0..=0xD7).contains(&marker) {
                        continue;
                    }
                    let mut seg_len_b = [0u8; 2];
                    if fh.read_exact(&mut seg_len_b).is_err() {
                        break;
                    }
                    let seg_len = u16::from_be_bytes(seg_len_b) as i64;
                    if matches!(
                        marker,
                        0xC0 | 0xC1 | 0xC2 | 0xC3 | 0xC5 | 0xC6 | 0xC7 | 0xC9 | 0xCA | 0xCB
                    ) {
                        let mut sof = [0u8; 5];
                        if fh.read_exact(&mut sof).is_ok() {
                            let h = u16::from_be_bytes([sof[1], sof[2]]);
                            let w = u16::from_be_bytes([sof[3], sof[4]]);
                            info.insert("width".into(), w.to_string());
                            info.insert("height".into(), h.to_string());
                            info.insert("format".into(), "JPEG".into());
                            return info;
                        }
                        break;
                    }
                    let skip = (seg_len - 2).max(0);
                    if fh.seek(SeekFrom::Current(skip)).is_err() {
                        break;
                    }
                }
            }
        }
        info
    })
}

#[pyfunction]
#[pyo3(signature = (path, max_bytes = 65536))]
pub fn read_text_preview_rs(py: Python<'_>, path: &str, max_bytes: usize) -> (String, bool, bool) {
    let p_owned = path.to_string();
    py.allow_threads(move || {
        let p = Path::new(&p_owned);
        let Ok(meta) = std::fs::metadata(p) else {
            return ("Unable to read file".to_string(), false, false);
        };
        let total_size = meta.len() as usize;
        let Ok(mut fh) = File::open(p) else {
            return ("Unable to open file".to_string(), false, false);
        };
        let cap = max_bytes.min(1024 * 1024);
        let mut raw = vec![0u8; cap];
        let Ok(n) = fh.read(&mut raw) else {
            return ("Unable to read file".to_string(), false, false);
        };
        let slice = &raw[..n];
        if slice.contains(&0u8) {
            return (String::new(), false, true);
        }
        let text = String::from_utf8_lossy(slice).into_owned();
        (text, total_size > max_bytes, false)
    })
}
