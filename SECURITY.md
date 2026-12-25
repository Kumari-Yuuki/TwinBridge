# Security Policy

## Scope

TwinBridge interacts with:
- **Bluetooth LE peripherals** (non-destructive GATT connections; never sends `0x15` pairing overwrite commands).
- **Virtual device drivers** on Windows (`usbip-win2` embedded inside `HIDMaestro.Core.dll` and optional `ViGEmBus v1.22.0`), which require Administrator privileges to create virtual PnP nodes.
- **Local loopback IPC** between Python and `HmBridge` bound strictly to `127.0.0.1` (default port `3250`, configurable via `--port` or `HYPERION_HMBRIDGE_PORT`).

## Reporting a Vulnerability

If you discover a security vulnerability (such as privilege-escalation risks, unsafe deserialization, or unexpected network exposure):

1. Please **do not** disclose exploit details in a public issue before the issue can be reviewed.
2. Open a private GitHub Security Advisory on the repository (or contact the maintainer via GitHub if advisories are enabled).
3. Include a minimal reproduction, affected version/commit, Windows build, and suggested remediation if available.

Maintainers aim to acknowledge valid reports promptly and coordinate a fix before public disclosure.
