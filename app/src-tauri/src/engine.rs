//! Owns the Python engine process: start, stdin/stdout/stderr plumbing, restart, shutdown.
//!
//! The webview can only (a) ask for the engine status, (b) write one JSON line to the engine's
//! stdin, and (c) restart the engine. It cannot run anything else.

use std::collections::VecDeque;
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::{AppHandle, Emitter};

#[cfg(unix)]
use std::os::unix::process::CommandExt;
#[cfg(windows)]
use std::os::windows::process::CommandExt;

/// Dev path baked in at compile time, used when nothing else finds the repository.
const BAKED_ROOT: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../..");
const STDERR_TAIL: usize = 30;

#[derive(Clone, Serialize)]
pub struct ExitInfo {
    pub code: Option<i32>,
    pub stderr: Vec<String>,
    pub log_path: String,
}

#[derive(Serialize)]
pub struct EngineStatus {
    pub running: bool,
    pub exit: Option<ExitInfo>,
    pub fake: bool,
    pub root: String,
}

enum Event {
    Line(String),
    Exit(ExitInfo),
}

#[derive(Default)]
struct State {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
    generation: u64,
    ready: bool,
    shutting_down: bool,
    backlog: Vec<Event>,
    stderr_tail: VecDeque<String>,
    exit: Option<ExitInfo>,
    fake: bool,
}

struct Inner {
    app: AppHandle,
    root: PathBuf,
    state: Mutex<State>,
    job: Option<job::Job>,
}

#[derive(Clone)]
pub struct Engine(Arc<Inner>);

fn looks_like_root(p: &Path) -> bool {
    p.join("voice").is_dir() && p.join("pyproject.toml").is_file()
}

/// VOXOMATA_ROOT, else a parent of the running exe (dev builds live in app/src-tauri/target),
/// else the path baked in at compile time.
pub fn find_root() -> PathBuf {
    if let Ok(v) = std::env::var("VOXOMATA_ROOT") {
        if !v.trim().is_empty() {
            return PathBuf::from(v);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        for dir in exe.ancestors().skip(1) {
            if looks_like_root(dir) {
                return dir.to_path_buf();
            }
        }
    }
    let baked = PathBuf::from(BAKED_ROOT);
    baked.canonicalize().map(strip_verbatim).unwrap_or(baked)
}

/// Where uv puts the interpreter of the repository's environment.
pub fn venv_python(root: &Path) -> PathBuf {
    let venv = root.join(".venv");
    if cfg!(windows) {
        venv.join("Scripts").join("python.exe")
    } else {
        venv.join("bin").join("python")
    }
}

/// `\\?\C:\x` becomes `C:\x`, because Python and cmd dislike the verbatim prefix.
fn strip_verbatim(p: PathBuf) -> PathBuf {
    match p.to_string_lossy().strip_prefix(r"\\?\") {
        Some(rest) => PathBuf::from(rest),
        None => p,
    }
}

impl Engine {
    pub fn new(app: AppHandle) -> Engine {
        let root = find_root();
        Engine(Arc::new(Inner { app, root, state: Mutex::new(State::default()), job: job::Job::new() }))
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, State> {
        self.0.state.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn log_path(&self) -> PathBuf {
        self.0.root.join("logs").join("engine.log")
    }

    fn emit(&self, st: &mut State, ev: Event) {
        if st.ready {
            Self::deliver(&self.0.app, ev);
        } else {
            st.backlog.push(ev);
        }
    }

    fn deliver(app: &AppHandle, ev: Event) {
        let _ = match ev {
            Event::Line(l) => app.emit("engine-line", l),
            Event::Exit(i) => app.emit("engine-exit", i),
        };
    }

    /// The webview is listening: flush what the engine said before that and report the status.
    pub fn ready(&self) -> EngineStatus {
        let mut st = self.lock();
        st.ready = true;
        for ev in st.backlog.drain(..) {
            Self::deliver(&self.0.app, ev);
        }
        EngineStatus {
            running: st.child.is_some() && st.exit.is_none(),
            // Also delivered as an event above or earlier; the front end treats both the same.
            exit: st.exit.clone(),
            fake: st.fake,
            root: self.0.root.to_string_lossy().into_owned(),
        }
    }

    pub fn send_line(&self, line: &str) -> Result<(), String> {
        if line.contains('\n') || line.contains('\r') {
            return Err("A message must be one line".into());
        }
        let mut st = self.lock();
        let stdin = st.stdin.as_mut().ok_or("The engine is not running")?;
        stdin
            .write_all(line.as_bytes())
            .and_then(|_| stdin.write_all(b"\n"))
            .and_then(|_| stdin.flush())
            .map_err(|e| format!("Could not write to the engine: {e}"))
    }

    pub fn start(&self) {
        let (generation, fake) = {
            let mut st = self.lock();
            st.generation += 1;
            st.exit = None;
            st.stderr_tail.clear();
            st.shutting_down = false;
            st.fake = cfg!(debug_assertions) && std::env::var("VOXOMATA_FAKE").map(|v| v == "1").unwrap_or(false);
            (st.generation, st.fake)
        };

        let root = &self.0.root;
        let venv_python = venv_python(root);
        let mut cmd;
        if fake {
            cmd = Command::new(if venv_python.is_file() { venv_python.clone() } else { PathBuf::from(if cfg!(windows) { "python" } else { "python3" }) });
            cmd.arg("-u").arg(root.join("app").join("fake_engine.py"));
        } else {
            cmd = Command::new(&venv_python);
            cmd.args(["-u", "-m", "voice.engine"]);
        }
        cmd.current_dir(root)
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        #[cfg(unix)]
        cmd.process_group(0); // its own group, so stop() can end everything it started

        let log = self.open_log();
        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                let msg = if venv_python.is_file() {
                    format!("Could not start {}: {e}", venv_python.display())
                } else {
                    let setup = if cfg!(windows) { "setup.cmd" } else { "setup.sh" };
                    format!("Voxomata is not set up yet. Run {setup} in its folder, then try again. Looked for {}", venv_python.display())
                };
                self.record_stderr(generation, &log, msg);
                self.finish(generation, None);
                return;
            }
        };
        if let Some(job) = &self.0.job {
            job.assign(&child);
        }
        let stdin = child.stdin.take();
        let stdout = child.stdout.take();
        let stderr = child.stderr.take();
        {
            let mut st = self.lock();
            st.child = Some(child);
            st.stdin = stdin;
        }

        if let Some(out) = stdout {
            let me = self.clone();
            thread::spawn(move || me.read_stdout(generation, out));
        }
        if let Some(err) = stderr {
            let me = self.clone();
            let log = log.clone();
            thread::spawn(move || {
                let mut r = BufReader::new(err);
                let mut buf = Vec::new();
                while matches!(r.read_until(b'\n', &mut buf), Ok(n) if n > 0) {
                    let line = String::from_utf8_lossy(&buf).trim_end().to_string();
                    buf.clear();
                    me.record_stderr(generation, &log, line);
                }
            });
        }
    }

    fn open_log(&self) -> Arc<Mutex<Option<File>>> {
        let path = self.log_path();
        if let Some(dir) = path.parent() {
            let _ = fs::create_dir_all(dir);
        }
        let mut f = OpenOptions::new().create(true).append(true).open(&path).ok();
        if let Some(f) = f.as_mut() {
            let secs = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
            let _ = writeln!(f, "--- engine start (unix time {secs}) ---");
        }
        Arc::new(Mutex::new(f))
    }

    fn record_stderr(&self, generation: u64, log: &Arc<Mutex<Option<File>>>, line: String) {
        if let Some(f) = log.lock().unwrap_or_else(|e| e.into_inner()).as_mut() {
            let _ = writeln!(f, "{line}");
        }
        let mut st = self.lock();
        if st.generation == generation {
            if st.stderr_tail.len() >= STDERR_TAIL {
                st.stderr_tail.pop_front();
            }
            st.stderr_tail.push_back(line);
        }
    }

    fn read_stdout(&self, generation: u64, out: std::process::ChildStdout) {
        let mut r = BufReader::new(out);
        let mut buf = Vec::new();
        while matches!(r.read_until(b'\n', &mut buf), Ok(n) if n > 0) {
            let line = String::from_utf8_lossy(&buf).trim().to_string();
            buf.clear();
            if line.is_empty() {
                continue;
            }
            let mut st = self.lock();
            if st.generation != generation {
                return;
            }
            self.emit(&mut st, Event::Line(line));
        }
        // stdout closed: the engine is ending. Give it a moment to exit, then collect the exit code.
        let deadline = Instant::now() + Duration::from_secs(2);
        let code = loop {
            {
                let mut st = self.lock();
                if st.generation != generation {
                    return;
                }
                match st.child.as_mut().map(|c| c.try_wait()) {
                    Some(Ok(Some(status))) => break status.code(),
                    Some(Ok(None)) if Instant::now() < deadline => {}
                    Some(Ok(None)) => {
                        if let Some(c) = st.child.as_mut() {
                            let _ = c.kill();
                            let _ = c.wait();
                        }
                        break None;
                    }
                    _ => break None,
                }
            }
            thread::sleep(Duration::from_millis(50));
        };
        thread::sleep(Duration::from_millis(150)); // let the stderr reader catch up
        self.finish(generation, code);
    }

    fn finish(&self, generation: u64, code: Option<i32>) {
        let mut st = self.lock();
        if st.generation != generation || st.shutting_down {
            return;
        }
        st.child = None;
        st.stdin = None;
        let info = ExitInfo {
            code,
            stderr: st.stderr_tail.iter().cloned().collect(),
            log_path: self.log_path().to_string_lossy().into_owned(),
        };
        st.exit = Some(info.clone());
        self.emit(&mut st, Event::Exit(info));
    }

    /// Close stdin, wait briefly for a clean exit, then kill the process and everything it started.
    pub fn stop(&self) {
        let child = {
            let mut st = self.lock();
            st.shutting_down = true;
            st.generation += 1; // silences the reader threads
            st.stdin = None; // closing stdin is the polite "please end"
            st.child.take()
        };
        if let Some(mut child) = child {
            let deadline = Instant::now() + Duration::from_secs(3);
            loop {
                match child.try_wait() {
                    Ok(Some(_)) => break,
                    Ok(None) if Instant::now() < deadline => thread::sleep(Duration::from_millis(50)),
                    _ => {
                        let _ = child.kill();
                        let _ = child.wait();
                        break;
                    }
                }
            }
        }
        // Anything the engine started (claude, node, ...) goes too.
        if let Some(job) = &self.0.job {
            job.terminate();
        }
    }

    pub fn restart(&self) {
        self.stop();
        self.start();
    }
}

#[cfg(windows)]
mod job {
    use std::ffi::c_void;
    use std::mem::{size_of, zeroed};
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use std::ptr::null;
    use windows_sys::Win32::Foundation::HANDLE;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
        TerminateJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    /// A job object that kills every process in it when the last handle closes, which also happens
    /// when this app crashes. The handle is never closed on purpose.
    pub struct Job(HANDLE);
    unsafe impl Send for Job {}
    unsafe impl Sync for Job {}

    impl Job {
        pub fn new() -> Option<Job> {
            unsafe {
                let h = CreateJobObjectW(null(), null());
                if h.is_null() {
                    return None;
                }
                let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = zeroed();
                info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                let ok = SetInformationJobObject(
                    h,
                    JobObjectExtendedLimitInformation,
                    &info as *const _ as *const c_void,
                    size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
                );
                if ok == 0 {
                    return None;
                }
                Some(Job(h))
            }
        }

        pub fn assign(&self, child: &Child) {
            unsafe {
                AssignProcessToJobObject(self.0, child.as_raw_handle() as HANDLE);
            }
        }

        pub fn terminate(&self) {
            unsafe {
                TerminateJobObject(self.0, 1);
            }
        }
    }
}

/// The process group of the engine. Unlike a Windows job it does nothing when this app crashes. Then the engine's
/// stdin closes, so it ends by itself, and so does the claude that it runs.
#[cfg(unix)]
mod job {
    use std::process::Child;
    use std::sync::atomic::{AtomicI32, Ordering};
    use std::thread::sleep;
    use std::time::Duration;

    pub struct Job(AtomicI32);

    impl Job {
        pub fn new() -> Option<Job> {
            Some(Job(AtomicI32::new(0)))
        }

        /// The child was started with process_group(0), so its id is also the id of its group.
        pub fn assign(&self, child: &Child) {
            self.0.store(child.id() as i32, Ordering::SeqCst);
        }

        /// Ask what is left of the group to end, then make it.
        pub fn terminate(&self) {
            let group = self.0.swap(0, Ordering::SeqCst);
            if group <= 1 {
                return; // 0 is this app's own group, and -1 would mean every process
            }
            // SAFETY: killpg only sends a signal. It fails harmlessly if the group is gone.
            unsafe {
                if libc::killpg(group, libc::SIGTERM) != 0 {
                    return;
                }
                for _ in 0..10 {
                    sleep(Duration::from_millis(50));
                    if libc::killpg(group, 0) != 0 {
                        return;
                    }
                }
                libc::killpg(group, libc::SIGKILL);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_interpreter_is_where_uv_puts_it() {
        let expected = if cfg!(windows) { ".venv/Scripts/python.exe" } else { ".venv/bin/python" };
        assert_eq!(venv_python(Path::new("root")), Path::new("root").join(expected));
    }
}
