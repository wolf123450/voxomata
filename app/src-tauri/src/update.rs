//! Updates an unpacked release from the releases on GitHub.
//!
//! A release is a folder: the app, the Python code beside it, and what the setup added (.venv, models, settings, data).
//! The new version is downloaded, checked and made ready in `.update/new` while the app runs. That includes its own
//! .venv. Installing it only moves folders, so it takes a moment, and it can be undone when a move fails.
//!
//! What is in `.update`:
//! - `new`       the new version
//! - `ready`     the release in `new`, as JSON. Only there when `new` is complete
//! - `old`       the version that was replaced. Deleted at the next start
//! - `swapping`  the names that are being moved. If it is there at the start, the app stopped halfway

use std::fs::{self, File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::sleep;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

const API: &str = "https://api.github.com/repos/wolf123450/voxomata/releases?per_page=20";
const DOWNLOADS: &str = "https://github.com/wolf123450/voxomata/releases/download/";
const APP: &str = if cfg!(windows) { "voxomata.exe" } else { "Voxomata.app" };
const TARGET: &str = if cfg!(windows) { "windows-x64" } else { "mac-arm64" };
const FOLDER: &str = "Voxomata"; // in the zip file
const MAX_SIZE: u64 = 500 << 20;
const STOPPED: &str = "Stopped.";

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Release {
    pub version: String,
    pub notes: String,
    pub page: String,
    pub date: String,
    url: String,
    size: u64,
    sha256: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Phase {
    /// No newer version is known.
    Idle,
    Checking,
    Available,
    Downloading,
    Preparing,
    /// Everything is in place. It is installed at a restart, or when the app closes.
    Ready,
    Installing,
}

#[derive(Clone, Debug, Serialize)]
pub struct Status {
    pub version: String,
    /// False when the app was built from source. Then it only says that there is a new version.
    pub can_install: bool,
    pub phase: Phase,
    pub release: Option<Release>,
    /// Of the download, from 0 to 1.
    pub progress: f64,
    pub step: String,
    pub error: Option<String>,
    /// Unix time in milliseconds of the last check that worked.
    pub checked: Option<u64>,
}

struct Inner {
    root: PathBuf,
    api: String,
    downloads: String,
    status: Mutex<Status>,
    /// Held by whoever changes files in `.update`.
    files: Mutex<()>,
    child: Mutex<Option<Child>>,
    stop: AtomicBool,
    emit: Box<dyn Fn(&Status) + Send + Sync>,
}

#[derive(Clone)]
pub struct Updater(Arc<Inner>);

// --- what a release is

#[derive(Deserialize)]
struct ApiRelease {
    tag_name: String,
    #[serde(default)]
    draft: bool,
    body: Option<String>,
    html_url: String,
    published_at: Option<String>,
    #[serde(default)]
    assets: Vec<ApiAsset>,
}

#[derive(Deserialize)]
struct ApiAsset {
    name: String,
    size: u64,
    digest: Option<String>,
    browser_download_url: String,
}

/// "1.2.3" as numbers. Anything else is not a version of this app.
fn numbers(version: &str) -> Option<[u32; 3]> {
    let parts: Vec<u32> = version.split('.').map(|p| p.parse().ok()).collect::<Option<_>>()?;
    parts.try_into().ok()
}

/// The newest release that is newer than `current` and has a checksummed zip file for this system.
fn newest(json: &str, current: &str, downloads: &str) -> Result<Option<Release>, String> {
    let all: Vec<ApiRelease> = serde_json::from_str(json).map_err(|e| format!("GitHub sent an answer that makes no sense: {e}"))?;
    let current = numbers(current);
    let usable = all.into_iter().filter(|r| !r.draft).filter_map(|r| {
        let version = r.tag_name.strip_prefix('v')?.to_string();
        let order = numbers(&version).filter(|v| Some(*v) > current)?;
        let name = format!("Voxomata-{version}-{TARGET}.zip");
        let asset = r.assets.into_iter().find(|a| a.name == name)?;
        let sha256 = asset.digest?.strip_prefix("sha256:")?.to_ascii_lowercase();
        if !asset.browser_download_url.starts_with(downloads) || asset.size > MAX_SIZE {
            return None;
        }
        let release = Release {
            version,
            notes: r.body.unwrap_or_default(),
            page: r.html_url,
            date: r.published_at.unwrap_or_default(),
            url: asset.browser_download_url,
            size: asset.size,
            sha256,
        };
        Some((order, release))
    });
    Ok(usable.max_by_key(|(order, _)| *order).map(|(_, release)| release))
}

fn sha256(path: &Path) -> std::io::Result<String> {
    let mut file = File::open(path)?;
    let mut hash = Sha256::new();
    let mut buffer = vec![0; 1 << 16];
    loop {
        match file.read(&mut buffer)? {
            0 => break,
            n => hash.update(&buffer[..n]),
        }
    }
    Ok(hash.finalize().iter().map(|b| format!("{b:02x}")).collect())
}

/// The version in the pyproject.toml of an unpacked release.
fn version_in(folder: &Path) -> Option<String> {
    let text = fs::read_to_string(folder.join("pyproject.toml")).ok()?;
    let line = text.lines().find_map(|l| l.strip_prefix("version = \""))?;
    line.split('"').next().map(str::to_string)
}

// --- moving files

fn dir(root: &Path) -> PathBuf {
    root.join(".update")
}

fn exists(path: &Path) -> bool {
    path.symlink_metadata().is_ok()
}

fn remove(path: &Path) -> std::io::Result<()> {
    match path.symlink_metadata() {
        Ok(m) if m.is_dir() => fs::remove_dir_all(path),
        Ok(_) => fs::remove_file(path),
        Err(_) => Ok(()),
    }
}

/// On Windows a virus scanner or a program that is just ending can hold a file for a moment.
fn move_to(from: &Path, to: &Path) -> Result<(), String> {
    let mut tries = if cfg!(windows) { 20 } else { 1 };
    loop {
        match fs::rename(from, to) {
            Ok(()) => return Ok(()),
            Err(_) if tries > 1 => sleep(Duration::from_millis(150)),
            Err(e) => return Err(format!("Could not move {}: {e}. Another program may be using it.", from.display())),
        }
        tries -= 1;
    }
}

/// Put `.update/new` in place, and what it replaces in `.update/old`. If a move fails, everything goes back.
fn swap(root: &Path) -> Result<(), String> {
    let (new, old) = (dir(root).join("new"), dir(root).join("old"));
    let mut names: Vec<String> = fs::read_dir(&new)
        .map_err(|e| format!("The new version is not there: {e}"))?
        .filter_map(|e| e.ok()?.file_name().into_string().ok())
        .collect();
    names.sort_by_key(|n| (n == APP, n.clone())); // the app last, because it can finish or undo the rest
    if names.last().map(String::as_str) != Some(APP) {
        return Err("The new version is not complete.".into());
    }
    let start = || -> std::io::Result<()> {
        remove(&old)?;
        fs::create_dir_all(&old)?;
        fs::write(dir(root).join("swapping"), names.join("\n"))
    };
    start().map_err(|e| format!("Could not write to {}: {e}", dir(root).display()))?;

    let moved = names.iter().try_for_each(|name| {
        if exists(&root.join(name)) {
            move_to(&root.join(name), &old.join(name))?;
        }
        move_to(&new.join(name), &root.join(name))
    });
    if let Err(e) = moved {
        undo(root, &names).map_err(|again| format!("{e} Putting the old version back failed too: {again}"))?;
        return Err(e);
    }
    let _ = remove(&dir(root).join("ready"));
    let _ = remove(&dir(root).join("swapping"));
    Ok(())
}

/// Works from any point in `swap`: a name that is not in `new` was put in place, and a name in `old` was replaced.
fn undo(root: &Path, names: &[String]) -> Result<(), String> {
    let (new, old) = (dir(root).join("new"), dir(root).join("old"));
    for name in names.iter().rev() {
        let place = root.join(name);
        if !exists(&new.join(name)) && exists(&place) {
            move_to(&place, &new.join(name))?;
        }
        if exists(&old.join(name)) {
            move_to(&old.join(name), &place)?;
        }
    }
    remove(&dir(root).join("swapping")).map_err(|e| e.to_string())
}

/// If the app stopped while it moved files, put the old version back. Call it before anything looks for the files.
pub fn recover(exe: &Path) {
    let Some(root) = exe.ancestors().skip(1).find(|d| dir(d).join("swapping").is_file()) else { return };
    let names: Vec<String> = fs::read_to_string(dir(root).join("swapping")).unwrap_or_default().lines().map(str::to_string).collect();
    let new = dir(root).join("new");
    let result = if names.iter().all(|n| !exists(&new.join(n))) {
        // Every file was in place already.
        let _ = remove(&dir(root).join("ready"));
        remove(&dir(root).join("swapping")).map_err(|e| e.to_string())
    } else {
        undo(root, &names)
    };
    if let Err(e) = result {
        eprintln!("the update that stopped halfway could not be undone: {e}");
    }
}

// --- the updater

fn system_tool(name: &str) -> PathBuf {
    if cfg!(windows) {
        PathBuf::from(std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into())).join("System32").join(format!("{name}.exe"))
    } else {
        Path::new("/usr/bin").join(name)
    }
}

/// An app that was opened from the Finder or Start menu does not always get the PATH of a terminal.
fn find_uv() -> Option<PathBuf> {
    let name = if cfg!(windows) { "uv.exe" } else { "uv" };
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(PathBuf::from);
    let mut places: Vec<PathBuf> = std::env::var_os("PATH").map(|p| std::env::split_paths(&p).collect()).unwrap_or_default();
    places.extend(home.iter().flat_map(|h| [h.join(".local/bin"), h.join(".cargo/bin")]));
    if cfg!(unix) {
        places.extend(["/opt/homebrew/bin", "/usr/local/bin"].map(PathBuf::from));
    }
    places.into_iter().map(|p| p.join(name)).find(|p| p.is_file())
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_millis() as u64).unwrap_or(0)
}

impl Updater {
    pub fn new(root: PathBuf, exe: &Path, version: String, emit: impl Fn(&Status) + Send + Sync + 'static) -> Updater {
        // In a copy of the repository, an update would overwrite the source code.
        let can_install = exe.starts_with(root.join(APP)) && !root.join(".git").exists();
        Updater::with(root, can_install, version, API, DOWNLOADS, emit)
    }

    fn with(root: PathBuf, can_install: bool, version: String, api: &str, downloads: &str, emit: impl Fn(&Status) + Send + Sync + 'static) -> Updater {
        let mut status = Status { version, can_install, phase: Phase::Idle, release: None, progress: 0.0, step: String::new(), error: None, checked: None };
        if can_install {
            let ready = fs::read_to_string(dir(&root).join("ready")).ok().and_then(|t| serde_json::from_str::<Release>(&t).ok());
            // The version in the folder counts, because the file could be from another one.
            if let Some(r) = ready.filter(|r| numbers(&r.version) > numbers(&status.version) && version_in(&dir(&root).join("new")).as_ref() == Some(&r.version)) {
                status.phase = Phase::Ready;
                status.release = Some(r);
            }
        }
        Updater(Arc::new(Inner {
            root,
            api: api.into(),
            downloads: downloads.into(),
            status: Mutex::new(status),
            files: Mutex::new(()),
            child: Mutex::new(None),
            stop: AtomicBool::new(false),
            emit: Box::new(emit),
        }))
    }

    /// Delete what an earlier update left. The old .venv has many files, so do not wait for this.
    pub fn clean_up(&self) {
        if !self.status().can_install || !dir(&self.0.root).is_dir() {
            return;
        }
        let _files = lock(&self.0.files);
        let keep = self.status().phase == Phase::Ready;
        for name in ["old", "unpack", "release.zip"] {
            let _ = remove(&dir(&self.0.root).join(name));
        }
        if !keep {
            let _ = remove(&dir(&self.0.root));
        }
    }

    pub fn status(&self) -> Status {
        lock(&self.0.status).clone()
    }

    fn change(&self, f: impl FnOnce(&mut Status)) {
        let status = {
            let mut st = lock(&self.0.status);
            f(&mut st);
            st.clone()
        };
        (self.0.emit)(&status);
    }

    /// Go to `to`, but only from one of `from`, so two of these never run at the same time.
    fn begin(&self, from: &[Phase], to: Phase) -> Option<Status> {
        let before = {
            let mut st = lock(&self.0.status);
            if !from.contains(&st.phase) {
                return None;
            }
            let before = st.clone();
            st.phase = to;
            st.error = None;
            st.progress = 0.0;
            st.step.clear();
            self.0.stop.store(false, Ordering::SeqCst);
            before
        };
        self.change(|_| {});
        Some(before)
    }

    /// Ask GitHub for a newer version. Does nothing while an update is under way.
    pub fn check(&self) {
        let Some(before) = self.begin(&[Phase::Idle, Phase::Available, Phase::Ready], Phase::Checking) else { return };
        let found = self.ask_github(&before.version);
        self.change(|st| {
            st.phase = before.phase;
            match found {
                Err(e) => st.error = Some(e),
                Ok(found) => {
                    st.checked = Some(now());
                    let known = before.release.as_ref().map(|r| &r.version);
                    if before.phase == Phase::Ready && found.as_ref().is_none_or(|r| Some(&r.version) == known) {
                        return; // what is ready is still the newest
                    }
                    st.phase = if found.is_some() { Phase::Available } else { Phase::Idle };
                    st.release = found;
                }
            }
        });
    }

    fn ask_github(&self, current: &str) -> Result<Option<Release>, String> {
        // Not in .update, because a copy that was built from source has none.
        let answer = std::env::temp_dir().join(format!("voxomata-releases-{}-{:p}.json", std::process::id(), self.0));
        let result = self
            .curl(&self.0.api, &answer, 2 << 20, &mut || {})
            .and_then(|_| fs::read_to_string(&answer).map_err(|e| e.to_string()));
        let _ = remove(&answer);
        newest(&result?, current, &self.0.downloads)
    }

    /// Download the new version and make it ready. The app can be used meanwhile.
    pub fn prepare(&self) {
        if !self.status().can_install {
            return;
        }
        let Some(before) = self.begin(&[Phase::Available], Phase::Downloading) else { return };
        let Some(release) = before.release else { return };
        let result = {
            let _files = lock(&self.0.files);
            let result = self.make_ready(&release);
            if result.is_err() {
                for name in ["new", "unpack", "release.zip"] {
                    let _ = remove(&dir(&self.0.root).join(name));
                }
            }
            result
        };
        self.change(|st| {
            st.step.clear();
            st.phase = if result.is_ok() { Phase::Ready } else { Phase::Available };
            st.error = result.err().filter(|e| e != STOPPED);
        });
    }

    fn make_ready(&self, release: &Release) -> Result<(), String> {
        let up = dir(&self.0.root);
        let (zip, unpack, new) = (up.join("release.zip"), up.join("unpack"), up.join("new"));
        let start = || -> std::io::Result<()> {
            for path in [&up.join("ready"), &new, &unpack, &zip] {
                remove(path)?;
            }
            fs::create_dir_all(&unpack)
        };
        start().map_err(|e| format!("Could not write to {}: {e}", up.display()))?;

        let mut shown = 0.0;
        self.curl(&release.url, &zip, MAX_SIZE, &mut || {
            let got = zip.metadata().map(|m| m.len()).unwrap_or(0) as f64 / release.size.max(1) as f64;
            if got - shown >= 0.01 {
                shown = got;
                self.change(|st| st.progress = got.min(1.0));
            }
        })?;
        let sum = sha256(&zip).map_err(|e| format!("Could not read the download: {e}"))?;
        if sum != release.sha256 {
            return Err("The download is not the file that GitHub lists, so it was deleted. Try again.".into());
        }

        self.change(|st| (st.phase, st.step) = (Phase::Preparing, "Unpacking".into()));
        // These keep the links, permissions and signature of a Mac app.
        let mut cmd = Command::new(system_tool(if cfg!(windows) { "tar" } else { "ditto" }));
        if cfg!(windows) {
            cmd.arg("-xf").arg(&zip).arg("-C").arg(&unpack);
        } else {
            cmd.args(["-x", "-k"]).arg(&zip).arg(&unpack);
        }
        self.run(cmd, "Unpacking the download", &mut || {})?;
        let folder = unpack.join(FOLDER);
        let complete = [APP, "voice", "bridge", "uv.lock", "setup_models.py"].iter().all(|n| folder.join(n).exists());
        if !complete || version_in(&folder).as_ref() != Some(&release.version) {
            return Err("The download is not a complete release of this version.".into());
        }
        move_to(&folder, &new)?;
        let _ = remove(&unpack);
        let _ = remove(&zip);

        self.change(|st| st.step = "Getting the Python packages".into());
        let uv = find_uv().ok_or("uv was not found. Install it from docs.astral.sh/uv and try again.")?;
        // Relocatable, because the folder is moved later.
        for args in [&["venv", "--relocatable", ".venv"][..], &["sync", "--frozen", "--no-dev"]] {
            let mut cmd = Command::new(&uv);
            cmd.args(args).current_dir(&new).env("UV_SYSTEM_CERTS", "1").env_remove("VIRTUAL_ENV").env_remove("UV_PROJECT_ENVIRONMENT");
            self.run(cmd, "Getting the Python packages", &mut || {})?;
        }

        self.change(|st| st.step = "Getting the speech models".into());
        let mut cmd = Command::new(crate::engine::venv_python(&new));
        cmd.args(["-u", "setup_models.py"]).current_dir(&new);
        cmd.env("VOXOMATA_MODELS", self.0.root.join("models")).env("PYTHONUTF8", "1").env("PYTHONDONTWRITEBYTECODE", "1");
        self.run(cmd, "Getting the speech models", &mut || {})?;

        let text = serde_json::to_string(release).map_err(|e| e.to_string())?;
        fs::write(up.join("ready"), text).map_err(|e| format!("Could not write to {}: {e}", up.display()))
    }

    /// Stop a download or the preparation.
    pub fn cancel(&self) {
        self.0.stop.store(true, Ordering::SeqCst);
        if let Some(child) = lock(&self.0.child).as_mut() {
            let _ = child.kill();
        }
    }

    /// Put the new version in place. The engine must not run. The app must restart afterwards.
    /// False if there is nothing to install.
    pub fn install(&self) -> Result<bool, String> {
        if self.begin(&[Phase::Ready], Phase::Installing).is_none() {
            return Ok(false);
        }
        let result = {
            let _files = lock(&self.0.files);
            swap(&self.0.root)
        };
        if let Err(e) = &result {
            self.log(e);
            self.change(|st| (st.phase, st.error) = (Phase::Ready, Some(e.clone())));
        }
        result.map(|_| true)
    }

    // --- running other programs

    fn curl(&self, url: &str, to: &Path, max: u64, tick: &mut dyn FnMut()) -> Result<(), String> {
        let protocols = if url.starts_with("https:") { "=https" } else { "=http" }; // http only in the tests
        let mut cmd = Command::new(system_tool("curl"));
        cmd.args(["-q", "--fail", "--location", "--silent", "--show-error", "--connect-timeout", "20"]);
        cmd.args(["--speed-limit", "1000", "--speed-time", "60", "--retry", "2", "--user-agent", "voxomata-updater"]);
        cmd.args(["--proto", protocols, "--proto-redir", protocols, "--max-filesize", &max.to_string()]);
        if cfg!(windows) {
            cmd.arg("--ssl-revoke-best-effort"); // company networks often block the revocation lists
        }
        cmd.arg("--output").arg(to).args(["--url", url]);
        self.run(cmd, "Reaching GitHub", tick)
    }

    fn log_file(&self) -> std::io::Result<File> {
        let logs = self.0.root.join("logs");
        fs::create_dir_all(&logs)?;
        OpenOptions::new().create(true).append(true).read(true).open(logs.join("update.log"))
    }

    fn log(&self, line: &str) {
        if let Ok(mut f) = self.log_file() {
            let _ = writeln!(f, "{line}");
        }
    }

    /// Run a program without a window. What it prints goes to logs/update.log, and the last line of that to the error.
    fn run(&self, mut cmd: Command, what: &str, tick: &mut dyn FnMut()) -> Result<(), String> {
        let mut log = self.log_file().map_err(|e| format!("Could not write the log: {e}"))?;
        let _ = writeln!(log, "--- {what} (unix time {})", now() / 1000);
        let from = log.seek(SeekFrom::End(0)).unwrap_or(0);
        let copy = |f: &File| f.try_clone().map(Stdio::from).unwrap_or_else(|_| Stdio::null());
        cmd.stdin(Stdio::null()).stdout(copy(&log)).stderr(copy(&log));
        #[cfg(windows)]
        std::os::windows::process::CommandExt::creation_flags(&mut cmd, 0x0800_0000); // CREATE_NO_WINDOW

        {
            let mut child = lock(&self.0.child);
            if self.0.stop.load(Ordering::SeqCst) {
                return Err(STOPPED.into());
            }
            *child = Some(cmd.spawn().map_err(|e| format!("{what} failed: {e}"))?);
        }
        let status = loop {
            let done = lock(&self.0.child).as_mut().map(|c| c.try_wait());
            match done {
                Some(Ok(None)) => sleep(Duration::from_millis(100)),
                Some(Ok(Some(status))) => break Some(status),
                _ => break None,
            }
            tick();
        };
        *lock(&self.0.child) = None;
        if self.0.stop.load(Ordering::SeqCst) {
            return Err(STOPPED.into());
        }
        if status.is_some_and(|s| s.success()) {
            return Ok(());
        }
        let mut said = Vec::new();
        let _ = log.seek(SeekFrom::Start(from)).and_then(|_| log.read_to_end(&mut said));
        let said = String::from_utf8_lossy(&said);
        let last = said.lines().rev().map(str::trim).find(|l| !l.is_empty()).unwrap_or("It gave no reason.");
        Err(format!("{what} failed. {last}"))
    }
}

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufRead, BufReader};
    use std::net::TcpListener;

    /// A folder like an unpacked release, with what the setup and the user added.
    fn install_dir(name: &str) -> PathBuf {
        let root = std::env::temp_dir().join(format!("voxomata-update-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(root.join("data")).unwrap();
        fs::create_dir_all(root.join("models")).unwrap();
        fs::write(root.join("data/memory.json"), "notes").unwrap();
        fs::write(root.join("voice_config.json"), "settings").unwrap();
        code(&root, "0.1.0");
        root
    }

    fn code(folder: &Path, version: &str) {
        for name in ["voice", "bridge", ".venv"] {
            fs::create_dir_all(folder.join(name)).unwrap();
            fs::write(folder.join(name).join("a.txt"), version).unwrap();
        }
        fs::write(folder.join(APP), version).unwrap();
        fs::write(folder.join("uv.lock"), "version = 1\nrequires-python = \">=3.12\"\n\n[[package]]\nname = \"t\"\nversion = \"0\"\nsource = { virtual = \".\" }\n").unwrap();
        fs::write(folder.join("pyproject.toml"), format!("[project]\nname = \"t\"\nversion = \"{version}\"\nrequires-python = \">=3.12\"\n\n[tool.uv]\npackage = false\n")).unwrap();
        fs::write(folder.join("setup_models.py"), "import os, pathlib\npathlib.Path(os.environ['VOXOMATA_MODELS'], 'got').write_text('model')\n").unwrap();
    }

    fn staged(name: &str) -> PathBuf {
        let root = install_dir(name);
        fs::create_dir_all(dir(&root).join("new")).unwrap();
        code(&dir(&root).join("new"), "0.2.0");
        root
    }

    fn versions(root: &Path) -> Vec<String> {
        ["voice/a.txt", "bridge/a.txt", ".venv/a.txt", APP].iter().map(|n| fs::read_to_string(root.join(n)).unwrap_or_default()).collect()
    }

    fn release(tag: &str, target: &str, digest: Option<&str>, url: &str) -> serde_json::Value {
        let version = tag.trim_start_matches('v');
        serde_json::json!({"tag_name": tag, "draft": false, "body": "- Notes", "html_url": "page", "published_at": "2026-12-30T00:00:00Z",
            "assets": [{"name": format!("Voxomata-{version}-{target}.zip"), "size": 5, "digest": digest, "browser_download_url": url}]})
    }

    #[test]
    fn the_newest_usable_release_is_found() {
        let good = |tag| release(tag, TARGET, Some("sha256:AB"), "https://x/f.zip");
        let mut draft = good("v0.99.0");
        draft["draft"] = true.into();
        let list = serde_json::json!([
            good("v0.2.0"), good("v0.10.0"), good("v0.9.0"), draft, good("v0.11.0-beta"), good("nightly"),
            release("v0.12.0", "other", Some("sha256:ab"), "https://x/f.zip"),
            release("v0.13.0", TARGET, None, "https://x/f.zip"),
            release("v0.14.0", TARGET, Some("sha256:ab"), "https://elsewhere/f.zip"),
        ])
        .to_string();
        let found = newest(&list, "0.1.0", "https://x/").unwrap().unwrap();
        assert_eq!((found.version.as_str(), found.sha256.as_str(), found.notes.as_str()), ("0.10.0", "ab", "- Notes"));
        assert_eq!(newest(&list, "0.10.0", "https://x/").unwrap(), None);
        assert!(newest("<html>", "0.1.0", "https://x/").is_err());
    }

    #[test]
    fn a_swap_replaces_the_code_and_keeps_the_rest() {
        let root = staged("swap");
        swap(&root).unwrap();
        assert_eq!(versions(&root), ["0.2.0"; 4]);
        assert_eq!(fs::read_to_string(root.join("data/memory.json")).unwrap(), "notes");
        assert_eq!(fs::read_to_string(root.join("voice_config.json")).unwrap(), "settings");
        assert_eq!(versions(&dir(&root).join("old")), ["0.1.0"; 4]);
        assert!(!dir(&root).join("swapping").exists());
        fs::remove_dir_all(root).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn a_file_in_use_puts_everything_back() {
        use std::os::windows::fs::OpenOptionsExt;
        let root = staged("in-use");
        let held = OpenOptions::new().read(true).share_mode(0).open(root.join("voice/a.txt")).unwrap();
        assert!(swap(&root).unwrap_err().contains("voice"));
        drop(held);
        assert_eq!(versions(&root), ["0.1.0"; 4]);
        assert_eq!(versions(&dir(&root).join("new")), ["0.2.0"; 4]);
        swap(&root).unwrap(); // and it can be tried again
        assert_eq!(versions(&root), ["0.2.0"; 4]);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn a_swap_that_stopped_anywhere_is_undone_at_the_next_start() {
        let mut names: Vec<String> = [".venv", "bridge", "pyproject.toml", "setup_models.py", "uv.lock", "voice"].map(String::from).to_vec();
        names.push(APP.into());
        for steps in 0..=names.len() * 2 {
            let root = staged(&format!("stop-{steps}"));
            let (new, old) = (dir(&root).join("new"), dir(&root).join("old"));
            fs::create_dir_all(&old).unwrap();
            fs::write(dir(&root).join("swapping"), names.join("\n")).unwrap();
            for step in 0..steps {
                let name = &names[step / 2];
                if step % 2 == 0 {
                    fs::rename(root.join(name), old.join(name)).unwrap();
                } else {
                    fs::rename(new.join(name), root.join(name)).unwrap();
                }
            }
            recover(&root.join(APP));
            let expected = if steps == names.len() * 2 { "0.2.0" } else { "0.1.0" };
            assert_eq!(versions(&root), [expected; 4], "stopped after {steps} moves");
            assert!(!dir(&root).join("swapping").exists());
            fs::remove_dir_all(root).unwrap();
        }
    }

    #[test]
    fn a_copy_built_from_source_is_never_changed() {
        let root = install_dir("source");
        fs::create_dir_all(root.join(".git")).unwrap();
        let can = |exe: PathBuf| Updater::new(root.clone(), &exe, "0.1.0".into(), |_| {}).status().can_install;
        assert!(!can(root.join(APP)));
        fs::remove_dir(root.join(".git")).unwrap();
        assert!(can(root.join(APP)));
        assert!(!can(root.join("app/src-tauri/target/release").join(APP)));
        fs::remove_dir_all(root).unwrap();
    }

    /// Serves the files by path until the test ends.
    fn serve(files: Vec<(String, Vec<u8>)>, listener: TcpListener) {
        std::thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                let mut line = String::new();
                let mut reader = BufReader::new(&stream);
                let _ = reader.read_line(&mut line);
                let mut header = String::new();
                while reader.read_line(&mut header).is_ok_and(|n| n > 2) {
                    header.clear();
                }
                let path = line.split(' ').nth(1).unwrap_or("");
                let mut out = &stream;
                let _ = match files.iter().find(|(name, _)| name == path) {
                    Some((_, body)) => write!(out, "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", body.len()).and_then(|_| out.write_all(body)),
                    None => write!(out, "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"),
                };
            }
        });
    }

    /// An updater for `root` that finds version 0.2.0 on a server in this process.
    fn against_a_server(root: &Path, digest: Option<&str>) -> Updater {
        let build = root.join("build");
        fs::create_dir_all(build.join(FOLDER)).unwrap();
        code(&build.join(FOLDER), "0.2.0");
        fs::remove_dir_all(build.join(FOLDER).join(".venv")).unwrap();
        let zip = build.join("r.zip");
        let made = if cfg!(windows) {
            Command::new(system_tool("tar")).arg("-acf").arg(&zip).arg("-C").arg(&build).arg(FOLDER).status()
        } else {
            Command::new(system_tool("ditto")).args(["-c", "-k", "--keepParent"]).arg(build.join(FOLDER)).arg(&zip).status()
        };
        assert!(made.unwrap().success());
        let sum = format!("sha256:{}", sha256(&zip).unwrap());

        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://{}/", listener.local_addr().unwrap());
        let mut found = release("v0.2.0", TARGET, Some(digest.unwrap_or(&sum)), &format!("{base}r.zip"));
        found["assets"][0]["size"] = zip.metadata().unwrap().len().into();
        serve(vec![("/api".into(), serde_json::json!([found]).to_string().into_bytes()), ("/r.zip".into(), fs::read(&zip).unwrap())], listener);
        fs::remove_dir_all(build).unwrap();
        Updater::with(root.to_path_buf(), true, "0.1.0".into(), &format!("{base}api"), &base, |_| {})
    }

    #[test]
    fn an_update_from_the_check_to_the_new_version() {
        let root = install_dir("whole");
        let up = against_a_server(&root, None);
        assert!(!up.install().unwrap()); // nothing is ready yet
        up.check();
        assert_eq!(up.status().phase, Phase::Available, "{:?}", up.status());
        up.prepare();
        assert_eq!(up.status().phase, Phase::Ready, "{:?}", up.status());
        assert_eq!(versions(&root), ["0.1.0"; 4]);
        assert_eq!(fs::read_to_string(root.join("models/got")).unwrap(), "model");
        up.check();
        assert_eq!(up.status().phase, Phase::Ready); // still the newest

        // The app can be closed and opened in between.
        let again = Updater::with(root.clone(), true, "0.1.0".into(), "", "", |_| {});
        again.clean_up();
        assert_eq!(again.status().phase, Phase::Ready);
        assert!(again.install().unwrap());
        assert_eq!(fs::read_to_string(root.join(APP)).unwrap(), "0.2.0");
        let python = Command::new(crate::engine::venv_python(&root)).args(["-c", "import sys; print(sys.prefix)"]).output().unwrap();
        assert!(python.status.success(), "the environment must work after it was moved");
        assert!(!String::from_utf8_lossy(&python.stdout).contains(".update"));

        let after = Updater::with(root.clone(), true, "0.2.0".into(), "", "", |_| {});
        assert_eq!(after.status().phase, Phase::Idle);
        after.clean_up();
        assert!(!dir(&root).exists());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn a_download_with_another_checksum_is_refused() {
        let root = install_dir("checksum");
        let up = against_a_server(&root, Some("sha256:00"));
        up.check();
        up.prepare();
        let status = up.status();
        assert_eq!(status.phase, Phase::Available);
        assert!(status.error.unwrap().contains("not the file that GitHub lists"));
        assert!(!dir(&root).join("new").exists() && !dir(&root).join("release.zip").exists());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn a_failed_check_says_so_and_can_be_repeated() {
        let root = install_dir("offline");
        let port = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap(); // closed again at once
        let up = Updater::with(root.clone(), true, "0.1.0".into(), &format!("http://{port}/api"), "", |_| {});
        up.check();
        let status = up.status();
        assert_eq!((status.phase, status.checked), (Phase::Idle, None));
        assert!(status.error.unwrap().starts_with("Reaching GitHub failed."));
        fs::remove_dir_all(root).unwrap();
    }

    /// cargo test -- --ignored
    #[test]
    #[ignore = "asks the real GitHub"]
    fn github_lists_a_release_for_this_system() {
        let root = install_dir("live");
        let up = Updater::with(root.clone(), true, "0.0.1".into(), API, DOWNLOADS, |_| {});
        up.check();
        let release = up.status().release.expect("a release");
        let zip = root.join("r.zip");
        up.curl(&release.url, &zip, MAX_SIZE, &mut || {}).unwrap();
        assert_eq!(sha256(&zip).unwrap(), release.sha256);
        fs::remove_dir_all(root).unwrap();
    }
}
