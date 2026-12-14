fn main() {
    // tauri-build does not watch the icons, so without this a new icon never reaches the exe.
    println!("cargo:rerun-if-changed=icons");
    tauri_build::build()
}
