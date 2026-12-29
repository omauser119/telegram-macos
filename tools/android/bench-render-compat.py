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
