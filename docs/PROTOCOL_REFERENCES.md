# Switch 2 / NYXI Hyperion 3 Ultra BLE Protocol Notes

This document summarizes the key protocol details implemented in [core/jc2_protocol.py](../core/jc2_protocol.py) and [core/rumble_hd.py](../core/rumble_hd.py). Raw third-party reference dumps are intentionally excluded from the repository (archived locally in `.local_archive/docs/`, which is gitignored).

## 1. Advertisement Identification
- Manufacturer ID: `0x0553` (Nintendo BLE)
- Vendor ID (bytes `[3:5]`, LE): `0x057E`
- Product ID (bytes `[5:7]`, LE): `0x2067` (Left Joy-Con 2), `0x2066` (Right Joy-Con 2)

## 2. Key GATT Characteristics
| Role | UUID | Notes |
| --- | --- | --- |
| Common Input Report `0x05` | `ab7de9be-89fe-49ad-828f-118f09df7fd2` | Official Joy-Con 2 default (`32-bit` counter at `1000 Hz`, packed IMU at `0x30..0x3B`) |
| Side Input Report `0x07` (L) | `cc1bbbb5-7354-4d32-a716-a81cb241a32a` | NYXI / fallback report; carries Nintendo firmware `Power Info` byte at offset `1` |
| Side Input Report `0x08` (R) | `d5a9e01e-2ffc-4cca-b20c-8b67142bf442` | NYXI / fallback report; carries Nintendo firmware `Power Info` byte at offset `1` |
| Command Write (`0x0014`) | `649d4ac9-8eb7-4e6c-af44-1ea54fe5f005` | 8-byte header + payload (no 17-byte zero prefix) |
| Command Response #1 (`0x001A`) | `c765a961-d9d8-4d36-a20a-5315b111836a` | ACK (`[cmd, 0x01, ...]`) or rejection (`00 00 00 00 ...`) |
| HD Rumble Write (`0x0012`) | L: `289326cb-...` / R: `fa19b0fb-...` | 17-byte Output Report (`0x00`, `0x50 | seq`, three 5-byte subframes) |
| Rumble + Command (`0x0016`) | L: `ce49a830-...` / R: `65a724b3-...` | 17-byte zero prefix + 8-byte header + payload (Stage B fallback) |

> **Pairing Safety:** This project **never sends `0x15` Bluetooth pairing commands**, preserving existing Switch 2 console pairing records.

## 3. Dual-Protocol Handshake
1. **Stage A (Official Joy-Con 2):** Subscribes to `CMD_RESP_1_UUID` and `REPORT_05_UUID`, then sends `[0x09 0x07, 0x0C 0x02 0x37, 0x0C 0x04 0x37, 0x0A 0x02]` sequentially on `CMD_WRITE_UUID`, awaiting each command ACK (retrying once on `00000000` rejection so IMU initializes reliably).
2. **Stage B (NYXI Hyperion 3 Ultra / Fallback):** If no Report `0x05` arrives, unsubscribes `0x05` and initializes `0x07`/`0x08` via `INIT_CHAR_UUID` + `vib_cmd` (`0x0016`) + `RATE_DESC_UUID` (`85 00`).

## 4. Battery Reporting (`0x05` vs `0x07/0x08`)
- On official Joy-Con 2, `Report 0x05` bytes `[31:33]` (`0x1F`) report scaled voltage values (observed ~`3321..3442`), which produce false `0%` readings if mapped against a `3400..4150 mV` curve.
- `Report 0x07`/`0x08` (`0x000E`) returns Nintendo's calibrated `Power Info` byte at offset `1`: `ext = b & 1`, `charging = (b >> 1) & 1`, `level = (b >> 2) & 0x0F` (`0..9`).
- Note that direct GATT `READ` on `0x000E` returns `Read Not Permitted`; `NyxiBleManager` briefly subscribes via `NOTIFY` to capture one sample after connection and refreshes every `90s`.

## 5. Windows / Intel AX201 `ThroughputOptimized` Degradation Workaround
- On Windows with Intel Wireless Bluetooth combo adapters (observed on AX201 driver `22.10.0.2`), locking `BluetoothLEPreferredConnectionParameters.throughput_optimized` yields `15.0 ms` (`~160 Hz`) initially, then after ~`100 s` the host adapter silently throttles delivery to `~7 Hz` (L) / `~15 Hz` (R) while `get_connection_parameters()` continues reporting `15.0 ms / lat=0`.
- Closing the retained `BluetoothLEPreferredConnectionParametersRequest` handle and immediately re-acquiring `throughput_optimized` restores full `~160 Hz` without disconnecting.
- `NyxiBleManager._health_watchdog()` performs both:
  1. Proactive lock refresh every `75 s` (prevents hitting the ~100 s stall).
  2. Reactive auto-heal if Hz stays `< 30 Hz` while `conn_interval_ms <= 20 ms`.
- Updating the Intel Wireless Bluetooth driver is also recommended on affected machines.

## 6. Upstream References
- [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro) — Virtual HID/USB-IP device bridge library (`MIT`).
- [SDL3 `SDL_hidapi_switch2.c`](https://github.com/libsdl-org/SDL) — Quaternion IMU math & HD Rumble amplitude lookup tables.
