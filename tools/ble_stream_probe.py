import asyncio
from bleak import BleakScanner, BleakClient

NINTENDO_BLE_MFG_ID = 0x0553
INIT_CHAR_UUID = "00c5af5d-1964-4e30-8f51-1956f96bd282"
RATE_DESC_UUID = "679d5510-5a24-4dee-9557-95df80486ecb"
CMD_WRITE_UUID = "649d4ac9-8eb7-4e6c-af44-1ea54fe5f005"
VIB_CMD_L_UUID = "ce49a830-dced-48ae-931e-c8cf88aadbea"
VIB_CMD_R_UUID = "65a724b3-f1e7-4a61-8078-a342376b27ff"
CMD_RESP_1_UUID = "c765a961-d9d8-4d36-a20a-5315b111836a"
CMD_RESP_2_L_UUID = "63a3810f-aec7-474b-9010-3d52403cb996"
CMD_RESP_2_R_UUID = "640ca58e-0e88-410c-a7f3-426faf2b690b"
OTHER_NOTIFY_1 = "d3bd69d2-841c-4241-ab15-f86f406d2a80"
OTHER_NOTIFY_2 = "ab7de9be-89fe-49ad-828f-118f09df7fde"
REPORT_05_UUID = "ab7de9be-89fe-49ad-828f-118f09df7fd2"
REPORT_07_L_UUID = "cc1bbbb5-7354-4d32-a716-a81cb241a32a"
REPORT_08_R_UUID = "d5a9e01e-2ffc-4cca-b20c-8b67142bf442"


async def wait_for_nyxi(timeout=20.0):
    print(f"Waiting up to {timeout}s for NYXI / Switch 2 controllers...")
    found_map = {}
    first_event = asyncio.Event()

    def cb(dev, adv):
        name = dev.name or adv.local_name or ""
        mfg = adv.manufacturer_data or {}
        if NINTENDO_BLE_MFG_ID in mfg or "nyxi" in name.lower() or "nj22" in name.lower():
            if dev.address not in found_map:
                data = mfg.get(NINTENDO_BLE_MFG_ID, b"")
                pid = int.from_bytes(data[5:7], "little") if len(data) >= 7 else 0
                rmac = data[10:16].hex() if len(data) >= 16 else ""
                print(f"  Detected: {dev.address} name={name!r} PID=0x{pid:04X} rmac={rmac}")
                found_map[dev.address] = (dev, name, pid)
                first_event.set()

    async with BleakScanner(detection_callback=cb):
        try:
            await asyncio.wait_for(first_event.wait(), timeout=timeout)
            # Wait 1.5s more in case both L and R are advertising
            await asyncio.sleep(1.5)
        except asyncio.TimeoutError:
            pass

    return list(found_map.values())


async def run_test(dev, name, pid):
    is_left = (pid == 0x2067) or name.endswith("-L")
    side_report_uuid = REPORT_07_L_UUID if is_left else REPORT_08_R_UUID
    vib_cmd_uuid = VIB_CMD_L_UUID if is_left else VIB_CMD_R_UUID
    cmd_resp2_uuid = CMD_RESP_2_L_UUID if is_left else CMD_RESP_2_R_UUID

    print(f"\n=== Connecting to {name} ({dev.address}, side={'L' if is_left else 'R'}) ===")
    counts = {}
    last_ea_hex = None

    async with BleakClient(dev, timeout=15.0) as client:
        print("Connected!")

        def make_cb(label):
            def cb(sender, data: bytearray):
                nonlocal last_ea_hex
                c = counts.get(label, 0) + 1
                counts[label] = c
                hx = data.hex()
                if label == "resp1" and len(data) >= 1 and data[0] == 0xEA:
                    if hx != last_ea_hex:
                        print(f"  [{label} 0xEA CHANGED #{c}] len={len(data)} hex={hx}")
                        last_ea_hex = hx
                    return
                if c <= 10 or c % 40 == 0:
                    print(f"  [{label} #{c}] len={len(data)} hex={hx}")
            return cb

        # 1. Write 01 00 to 00c5af5d-...282 (handle 0x0005 in Switch 2 init)
        try:
            await client.write_gatt_char(INIT_CHAR_UUID, b"\x01\x00", response=True)
            print("  Wrote 01 00 to INIT_CHAR_UUID")
        except Exception as e:
            print(f"  INIT_CHAR_UUID write err: {e}")

        # 2. Subscribe to response/other notify channels
        for u, lbl in [
            (CMD_RESP_1_UUID, "resp1"),
            (cmd_resp2_uuid, "resp2"),
            (OTHER_NOTIFY_1, "other1"),
            (OTHER_NOTIFY_2, "other2"),
        ]:
            try:
                await client.start_notify(u, make_cb(lbl))
            except Exception as e:
                print(f"  notify {lbl} err: {e}")

        async def send_cmd_16(cmd_id, sub_id, payload=b""):
            hdr = bytes([cmd_id, 0x91, 0x01, sub_id, 0x00, len(payload), 0x00, 0x00])
            buf = b"\x00" * 17 + hdr + payload
            print(f"  [SEND 0x16] cmd=0x{cmd_id:02X} sub=0x{sub_id:02X}")
            await client.write_gatt_char(vib_cmd_uuid, buf, response=False)
            await asyncio.sleep(0.12)

        # Follow official JoyCon 2 init sequence
        await send_cmd_16(0x07, 0x01)
        await send_cmd_16(0x10, 0x01)
        await send_cmd_16(0x16, 0x01)
        await send_cmd_16(0x0A, 0x02, bytes([0x03, 0, 0, 0]))
        await send_cmd_16(0x09, 0x07, bytes([0x01, 0, 0, 0, 0, 0, 0, 0]))
        await send_cmd_16(0x0C, 0x02, bytes([0x37, 0, 0, 0]))
        await send_cmd_16(0x11, 0x03)
        await send_cmd_16(0x11, 0x01)
        await send_cmd_16(0x0C, 0x04, bytes([0x37, 0, 0, 0]))

        # 3. Write 85 00 to 679d5510-... descriptor on Report 0x07/0x08 and Report 0x05
        for svc in client.services:
            for ch in svc.characteristics:
                if ch.uuid in (REPORT_05_UUID, side_report_uuid):
                    for desc in ch.descriptors:
                        if desc.uuid == RATE_DESC_UUID:
                            try:
                                await client.write_gatt_descriptor(desc.handle, b"\x85\x00")
                                print(f"  Wrote 85 00 to rate desc handle=0x{desc.handle:04x} on {ch.uuid}")
                            except Exception as e:
                                print(f"  Rate desc write err on 0x{desc.handle:04x}: {e}")

        # 4. Subscribe to side report (0x07/0x08) AND common report (0x05)
        print(f"  Subscribing to side report {side_report_uuid}...")
        await client.start_notify(side_report_uuid, make_cb("side_r078"))
        await asyncio.sleep(2.5)
        print(f"  After 2.5s (side only): {counts}")

        print(f"  Subscribing to common report {REPORT_05_UUID}...")
        await client.start_notify(REPORT_05_UUID, make_cb("r05"))
        print("  >>> Listening for 5s (press buttons / move stick!) <<<")
        await asyncio.sleep(5.0)
        print(f"  Final counts: {counts}")


async def main():
    matches = await wait_for_nyxi(timeout=20.0)
    if not matches:
        print("No NYXI device found.")
        return
    for dev, name, pid in matches:
        await run_test(dev, name, pid)


if __name__ == "__main__":
    asyncio.run(main())
