import asyncio
from bleak import BleakScanner, BleakClient

NINTENDO_BLE_MFG_ID = 0x0553
CMD_WRITE_UUID = "649d4ac9-8eb7-4e6c-af44-1ea54fe5f005"
CMD_RESP_UUID = "c765a961-d9d8-4d36-a20a-5315b111836a"
REPORT_05_UUID = "ab7de9be-89fe-49ad-828f-118f09df7fd2"
REPORT_07_L_UUID = "cc1bbbb5-7354-4d32-a716-a81cb241a32a"
REPORT_08_R_UUID = "d5a9e01e-2ffc-4cca-b20c-8b67142bf442"


async def find_nyxi(timeout=10.0):
    print(f"Scanning {timeout}s for NYXI / Switch 2 controllers...")
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    matches = []
    for addr, (dev, adv) in found.items():
        name = dev.name or adv.local_name or ""
        mfg = adv.manufacturer_data or {}
        if NINTENDO_BLE_MFG_ID in mfg or "nyxi" in name.lower() or "nj22" in name.lower():
            data = mfg.get(NINTENDO_BLE_MFG_ID, b"")
            vid = int.from_bytes(data[3:5], "little") if len(data) >= 7 else 0
            pid = int.from_bytes(data[5:7], "little") if len(data) >= 7 else 0
            rmac = data[10:16].hex() if len(data) >= 16 else ""
            print(f"  Found: {addr} name={name!r} VID=0x{vid:04X} PID=0x{pid:04X} rmac={rmac} raw={data.hex()}")
            matches.append((dev, name, pid))
    return matches


async def test_controller(dev, name, pid):
    print(f"\n=== Testing {name} ({dev.address}, PID=0x{pid:04X}) ===")
    ea_count = 0
    pending: dict[tuple[int, int], asyncio.Future] = {}
    r05_count = 0
    r07_count = 0

    async with BleakClient(dev, timeout=15.0) as client:
        print("Connected!")

        def on_cmd_resp(sender, data: bytearray):
            nonlocal ea_count
            if len(data) >= 2 and data[0] == 0xEA:
                ea_count += 1
                if ea_count <= 2:
                    print(f"  [unsolicited 0xEA #{ea_count}] len={len(data)} hex={data.hex()}")
                return
            cmd_id = data[0] if len(data) > 0 else -1
            sub_id = data[3] if len(data) > 3 else -1
            print(f"  [CMD RESP] cmd=0x{cmd_id:02X} sub=0x{sub_id:02X} len={len(data)} hex={data.hex()}")
            fut = pending.pop((cmd_id, sub_id), None)
            if fut and not fut.done():
                fut.set_result(bytes(data))

        async def send_cmd(cmd_id: int, sub_id: int, payload: bytes = b"", transport: int = 0x01, timeout: float = 2.0):
            buf = bytes([cmd_id, 0x91, transport, sub_id, 0x00, len(payload), 0x00, 0x00]) + payload
            loop = asyncio.get_running_loop()
            fut = loop.create_future()
            pending[(cmd_id, sub_id)] = fut
            print(f"  [CMD SEND] cmd=0x{cmd_id:02X} sub=0x{sub_id:02X} hex={buf.hex()}")
            await client.write_gatt_char(CMD_WRITE_UUID, buf, response=False)
            try:
                return await asyncio.wait_for(fut, timeout=timeout)
            except asyncio.TimeoutError:
                pending.pop((cmd_id, sub_id), None)
                print(f"  [CMD TIMEOUT] cmd=0x{cmd_id:02X} sub=0x{sub_id:02X}")
                return None

        await client.start_notify(CMD_RESP_UUID, on_cmd_resp)
        await asyncio.sleep(0.3)

        # 1. Try setting Player 1 LED
        await send_cmd(0x09, 0x07, bytes([0x01, 0, 0, 0, 0, 0, 0, 0]))
        await asyncio.sleep(0.2)

        # 2. Try reading controller info (0x013000, len 0x40)
        await send_cmd(0x02, 0x04, bytes([0x40, 0x7E, 0x00, 0x00]) + (0x013000).to_bytes(4, "little"))
        await asyncio.sleep(0.2)

        # 3. Try reading stick calibration (0x0130A8, len 0x10)
        await send_cmd(0x02, 0x04, bytes([0x10, 0x7E, 0x00, 0x00]) + (0x0130A8).to_bytes(4, "little"))
        await asyncio.sleep(0.2)

        # 4. Try soft connection vibration preset
        await send_cmd(0x0A, 0x02, bytes([0x03, 0, 0, 0]))
        await asyncio.sleep(0.2)

        # 5. Subscribe to Input Report 0x05 and 0x07/0x08
        def on_r05(sender, data: bytearray):
            nonlocal r05_count
            r05_count += 1
            if r05_count <= 5 or r05_count % 30 == 0:
                btns = int.from_bytes(data[4:8], "little") if len(data) >= 8 else 0
                ls = data[10:13].hex() if len(data) >= 13 else ""
                rs = data[13:16].hex() if len(data) >= 16 else ""
                print(f"  [R05 #{r05_count}] len={len(data)} btns=0x{btns:08X} LS={ls} RS={rs} hex={data[:20].hex()}")

        def on_r078(sender, data: bytearray):
            nonlocal r07_count
            r07_count += 1
            if r07_count <= 5 or r07_count % 30 == 0:
                btns = int.from_bytes(data[2:4], "little") if len(data) >= 4 else 0
                st = data[5:8].hex() if len(data) >= 8 else ""
                print(f"  [R07/08 #{r07_count}] len={len(data)} btns=0x{btns:04X} ST={st} hex={data[:16].hex()}")

        await client.start_notify(REPORT_05_UUID, on_r05)
        side_uuid = REPORT_07_L_UUID if pid == 0x2067 else REPORT_08_R_UUID
        try:
            await client.start_notify(side_uuid, on_r078)
            print(f"  Subscribed to side report {side_uuid}")
        except Exception as e:
            print(f"  Side report subscribe err: {e}")

        # 6. Enable features (Buttons 0x01 | Sticks 0x02 | IMU 0x04 | Mouse 0x10 = 0x17, or 0x2F)
        await send_cmd(0x0C, 0x02, bytes([0x2F, 0, 0, 0]))
        await send_cmd(0x0C, 0x04, bytes([0x2F, 0, 0, 0]))

        # Wait 3s to see if reports start
        await asyncio.sleep(3.0)

        if r05_count == 0 and r07_count == 0:
            print("  No input reports yet; trying Select Input Report 0x05 and 0x07...")
            await send_cmd(0x03, 0x0A, bytes([0x05, 0, 0, 0]))
            await asyncio.sleep(2.0)
            if r05_count == 0 and r07_count == 0:
                await send_cmd(0x03, 0x0A, bytes([0x07 if pid == 0x2067 else 0x08, 0, 0, 0]))
                await asyncio.sleep(2.0)

        print(f"Done! ea_count={ea_count}, r05_count={r05_count}, r07_count={r07_count}")


async def main():
    matches = await find_nyxi(timeout=10.0)
    if not matches:
        print("No NYXI controller advertising right now.")
        return
    for dev, name, pid in matches:
        try:
            await test_controller(dev, name, pid)
        except Exception as e:
            print(f"Error testing {name}: {e}")


if __name__ == "__main__":
    asyncio.run(main())
