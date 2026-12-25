## Summary
Describe what changed and why.

## Verification
- [ ] `python -m compileall -q core gui tools tests gui_main.py hyperion3_pc.py build_exe.py` passes
- [ ] Offline tests pass (`HYPERION_SKIP_HW_TESTS=1` → `tests/verify_all.py` & `tests/verify_gui.py`)
- [ ] Live hardware / SDL2 checks (if applicable, note controller model & Windows build)

## Safety & Compliance Checklist
- [ ] **No `0x15` Bluetooth pairing commands** added or sent anywhere
- [ ] Changes comply with **GNU GPL v3.0** and preserve third-party license notices
- [ ] No hardcoded personal paths, MAC addresses, tokens, or secrets
- [ ] Updated `README.md` / `README.zh-CN.md` if user-facing behavior changed
