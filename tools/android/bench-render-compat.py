#!/usr/bin/env python3
"""Fork-only Android compat patch, identical for both baseline and renderer candidate."""
from pathlib import Path
root=Path("packages/Loom/Devkit")
platform=(root/"android/platform/src/platform.rs").read_text()
assert "fn set_cursor_style(&self, _style: CursorStyle) {}" in platform, (
    "Android cursor setter changed; no-op equivalence must be reviewed before benchmarking"
)
pointer=(root/"gpui/src/desktop/pointer.rs").read_text()
for kind,style in [(19,"ScrollUpDown"),(20,"ScrollUp"),(21,"ScrollDown")]:
    assert pointer.count(f"        {kind} => CursorStyle::{style},")==1
host=root/"android/host/build.rs"
s=host.read_text()
anchor='    patch(&out.join("desktop/window.rs"), &[FONTS, LOAD_FONTS])?;'
assert s.count(anchor)==1
host.write_text(s.replace(anchor,anchor+"""
    // Shared desktop source uses a newer GPUI revision than Android. Only this
    // Android build's temporary copy maps the three unsupported enum variants.
    // Android Platform::set_cursor_style is already a no-op, so IDs, held state,
    // input behavior, and visible cursor behavior remain exactly the same.
    patch(&out.join("desktop/pointer.rs"), &[
        ("        19 => CursorStyle::ScrollUpDown,", "        19 => CursorStyle::ResizeUpDown,"),
        ("        20 => CursorStyle::ScrollUp,", "        20 => CursorStyle::ResizeUp,"),
        ("        21 => CursorStyle::ScrollDown,", "        21 => CursorStyle::ResizeDown,"),
    ])?;
"""))
print("QA Android source adaptation: three cursor enum variants; only temporary host copy changes; no runtime input/render behavior change.")

# Three desktop proof/capture APIs are declared by the umbrella header but
# deliberately absent in Android's production host. All actual calls are in
# rust/runtime-proof/swift/PixelCapture.swift (LOOM_PIXEL_PROOF); the client
# has zero references. Keep the strict checker for every production symbol.
checker=root/"android/check-exports.sh"
s=checker.read_text()
old='grep -vx "$windows_only"'
new='grep -vxE "$windows_only|loom_host_fixture_animation|loom_proof_png|loom_proof_png_free"'
assert s.count(old)==1
checker.write_text(s.replace(old,new))

# Main Android host must share one loom-bridge registry with Telegram app Rust
# operations, exactly like upstream rust/window/src/lib.rs. The isolated helper
# DSO has its own process; never introduce that independent table into the
# main UI link. Same source and lock in both benchmark variants.
import os
if os.environ.get("BENCH_COMBINED") == "1":
    cargo=root/"android/host/Cargo.toml"
    s=cargo.read_text()
    app=(Path("rust/app").resolve())
    assert (app/"Cargo.toml").is_file()
    rel=os.path.relpath(app,cargo.parent.resolve())
    assert s.count("[dependencies]")==1 and 'telegram-rust =' not in s
    cargo.write_text(s.replace("[dependencies]","[dependencies]\n"+'telegram-rust = { path = "'+rel+'" }'))
    lib=root/"android/host/src/lib.rs"
    s=lib.read_text()
    assert s.count("extern crate loom_bridge as _;")==1
    lib.write_text(s.replace("extern crate loom_bridge as _;", "extern crate loom_bridge as _;\npub use telegram_rust;"))
    print("QA main Android host includes original telegram-rust crate; one Rust bridge instance per process.")

    # QA first-hit tracing. In the current standard Android Swift route these
    # native-page entrypoints should not run. A hit is diagnostic, not FPS.
    window=root/"gpui/src/desktop/window.rs"
    s=window.read_text()
    for name, anchor in [
      ("draw", "pub fn loom_host_page_draw(handle:u64, width:f32, height:f32, scale:f32) -> bool {"),
      ("place", "pub fn loom_host_page_place(handle: u64, width: f32, height: f32, scale: f32, x: f32, y: f32, zoom: f32, opacity: f64, is_flat: bool, background: u32) -> bool {"),
    ]:
        assert s.count(anchor)==1
        s=s.replace(anchor,anchor+"""
    #[cfg(target_os = "android")]
    {
        static QA_NATIVE_PAGE: std::sync::Once = std::sync::Once::new();
        QA_NATIVE_PAGE.call_once(|| log::info!("LOOM_QA_NATIVE_PAGE """+name+""" invoked"));
    }""")
    window.write_text(s)
