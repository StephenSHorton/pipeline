// No console window on Windows release builds (the app is macOS first; this only keeps a Windows build tidy).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    pipeline_app_lib::start()
}
