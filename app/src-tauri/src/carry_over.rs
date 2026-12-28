//! The app was called "Claude Voice" before. Its new identifier gives the web view a new, empty data
//! folder, so the window's own preferences (theme, open panels, sorting) are copied over once.
//!
//! Only the web view's local storage is copied. The old folder is never changed. The page itself
//! renames the keys, see app/src/utils/storage.ts.

use std::path::{Path, PathBuf};
use std::{fs, io};

const OLD_IDENTIFIER: &str = "com.local.claudevoice";

fn local_storage(app_data: &Path) -> PathBuf {
    app_data.join("EBWebView").join("Default").join("Local Storage").join("leveldb")
}

/// Copy the old app's local storage into `new`, this app's data folder, before the web view starts.
/// Returns false when there is nothing to do: no old data, or this app already has its own.
pub fn carry_over(new: &Path) -> io::Result<bool> {
    let from = local_storage(&new.with_file_name(OLD_IDENTIFIER));
    if new.join("EBWebView").exists() || !from.is_dir() {
        return Ok(false);
    }
    // Copied under another name first, so that a copy that fails halfway is never used.
    let part = new.join("carry-over.part");
    let copied = copy_files(&from, &part).and_then(|()| {
        let to = local_storage(new);
        fs::create_dir_all(to.parent().expect("the path has parents"))?;
        fs::rename(&part, to)
    });
    if copied.is_err() {
        let _ = fs::remove_dir_all(&part);
    }
    copied.map(|()| true)
}

fn copy_files(from: &Path, to: &Path) -> io::Result<()> {
    if to.exists() {
        fs::remove_dir_all(to)?;
    }
    fs::create_dir_all(to)?;
    for entry in fs::read_dir(from)? {
        let entry = entry?;
        // LOCK is empty, and an old app that is still open holds it.
        if entry.file_type()?.is_file() && entry.file_name() != "LOCK" {
            fs::copy(entry.path(), to.join(entry.file_name()))?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// An empty folder that stands in for %LOCALAPPDATA%.
    fn base(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("voxomata-test-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn old_data(base: &Path) -> PathBuf {
        let old = local_storage(&base.join(OLD_IDENTIFIER));
        fs::create_dir_all(&old).unwrap();
        for (name, text) in [("CURRENT", "MANIFEST-000001"), ("000003.log", "theme"), ("LOCK", "")] {
            fs::write(old.join(name), text).unwrap();
        }
        old
    }

    #[test]
    fn preferences_are_copied_once_and_the_old_ones_stay() {
        let base = base("copy");
        let old = old_data(&base);
        let new = base.join("com.local.voxomata");

        assert!(carry_over(&new).unwrap());
        let copy = local_storage(&new);
        assert_eq!(fs::read_to_string(copy.join("000003.log")).unwrap(), "theme");
        assert!(copy.join("CURRENT").is_file() && !copy.join("LOCK").exists());
        assert!(!new.join("carry-over.part").exists());
        assert_eq!(fs::read_dir(&old).unwrap().count(), 3);

        fs::write(copy.join("000003.log"), "changed since").unwrap();
        assert!(!carry_over(&new).unwrap());
        assert_eq!(fs::read_to_string(copy.join("000003.log")).unwrap(), "changed since");
        fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn nothing_happens_without_old_data() {
        let base = base("none");
        let new = base.join("com.local.voxomata");
        assert!(!carry_over(&new).unwrap());
        assert!(!new.exists());
        fs::remove_dir_all(base).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn a_copy_that_fails_leaves_nothing_behind() {
        use std::os::windows::fs::OpenOptionsExt;
        let base = base("fail");
        let old = old_data(&base);
        let new = base.join("com.local.voxomata");
        let held = fs::OpenOptions::new().read(true).share_mode(0).open(old.join("000003.log")).unwrap();
        assert!(carry_over(&new).is_err());
        assert!(!new.join("EBWebView").exists() && !new.join("carry-over.part").exists());
        drop(held);
        fs::remove_dir_all(base).unwrap();
    }
}
