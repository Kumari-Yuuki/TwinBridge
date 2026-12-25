# Diagnostic BLE Probe Scripts

Standalone diagnostic scripts moved out of the project root to keep the repository layout clean. None of these scripts send `0x15` Bluetooth pairing commands.

- `ble_scan_probe.py`: Scans nearby BLE devices for Nintendo/NYXI advertisements, inspects GATT services/characteristics, and listens to notify streams.
  ```powershell
  python tools/ble_scan_probe.py [timeout_sec]
  python tools/ble_scan_probe.py inspect <BLE_ADDRESS> [listen_sec]
  ```
- `ble_handshake_probe.py`: Tests `0x0014` command writes (`0x09 0x07` LED, `0x02 0x04` memory reads, `0x0A 0x02` vibration preset, `0x0C` feature flags) and monitors `0x05` / `0x07` / `0x08` notifications.
- `ble_stream_probe.py`: Tests the Stage B (`0x0005` + `0x0016` + `RATE_DESC 85 00`) initialization flow and prints live `0x07`/`0x08` and `0x05` packet counters.
