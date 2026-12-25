import asyncio
import sys
from bleak import BleakScanner, BleakClient

NINTENDO_COMPANY_ID = 0x057E  # 1406


async def scan_devices(timeout: float = 8.0):
    print(f"Scanning BLE devices for {timeout}s...")
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    candidates = []
    rows = []
    for addr, (dev, adv) in found.items():
        mfg = adv.manufacturer_data or {}
        name = dev.name or adv.local_name or ""
        rssi = adv.rssi
        svc_uuids = adv.service_uuids or []
        mfg_hex = {f"0x{k:04X}": v.hex() for k, v in mfg.items()}
        is_candidate = (
            NINTENDO_COMPANY_ID in mfg
            or any(
                kw in name.lower()
                for kw in ["joy-con", "joycon", "nyxi", "hyperion", "ns2", "pro controller", "nintendo", "switch", "gamepad"]
            )
        )
        rows.append((is_candidate, rssi if rssi is not None else -999, addr, name, mfg_hex, svc_uuids))
        if is_candidate:
            candidates.append((addr, name, rssi, mfg_hex, svc_uuids))

    rows.sort(key=lambda x: (not x[0], -x[1]))
    print(f"\nFound {len(rows)} BLE devices:")
    for is_cand, rssi, addr, name, mfg_hex, svc_uuids in rows:
        tag = "[MATCH] " if is_cand else "        "
        print(f"{tag}{addr} | RSSI={rssi:4} | Name={name!r} | Mfg={mfg_hex} | Svcs={svc_uuids}")
    return candidates


async def inspect_device(address: str, listen_sec: float = 8.0):
    print(f"\n=== Connecting to {address} ===")
    async with BleakClient(address, timeout=15.0) as client:
        print(f"Connected: {client.is_connected}")
        notify_chars = []
        for svc in client.services:
            print(f"\nService {svc.uuid} ({svc.description})")
            for ch in svc.characteristics:
                props = ",".join(ch.properties)
                extra = ""
                if "read" in ch.properties:
                    try:
                        val = await client.read_gatt_char(ch.uuid)
                        extra = f" | val={val.hex()} ({val!r})"
                    except Exception as e:
                        extra = f" | read_err={e}"
                print(f"  Char {ch.uuid} [handle=0x{ch.handle:04x}] props=[{props}]{extra}")
                for desc in ch.descriptors:
                    print(f"    Desc {desc.uuid} [handle=0x{desc.handle:04x}]")
                if "notify" in ch.properties or "indicate" in ch.properties:
                    notify_chars.append(ch.uuid)

        if notify_chars:
            print(f"\nSubscribing to {len(notify_chars)} notify/indicate characteristics for {listen_sec}s...")
            counts = {}

            def make_cb(u):
                def cb(sender, data: bytearray):
                    c = counts.get(u, 0) + 1
                    counts[u] = c
                    if c <= 10 or c % 50 == 0:
                        print(f"[NOTIFY {u} #{c}] len={len(data)} hex={data.hex()}")
                return cb

            for u in notify_chars:
                try:
                    await client.start_notify(u, make_cb(u))
                    print(f"  Subscribed: {u}")
                except Exception as e:
                    print(f"  Subscribe failed for {u}: {e}")

            await asyncio.sleep(listen_sec)
            print(f"Summary of notification counts: {counts}")
        else:
            print("No notify/indicate characteristics found.")


async def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "inspect" and len(sys.argv) >= 3:
        listen_sec = float(sys.argv[3]) if len(sys.argv) >= 4 else 10.0
        await inspect_device(sys.argv[2], listen_sec=listen_sec)
        return

    timeout = float(sys.argv[1]) if len(sys.argv) >= 2 else 8.0
    candidates = await scan_devices(timeout=timeout)
    if candidates:
        print(f"\nFound {len(candidates)} candidate controller(s). Auto-inspecting first match...")
        try:
            await inspect_device(candidates[0][0], listen_sec=6.0)
        except Exception as e:
            print(f"Inspect error: {e}")
    else:
        print("\nNo Joy-Con / Nintendo (0x057E) / NYXI BLE device matched during scan.")


if __name__ == "__main__":
    asyncio.run(main())
