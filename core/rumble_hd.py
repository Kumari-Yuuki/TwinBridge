"""Joy-Con 1 4-byte HD rumble blocks -> Joy-Con 2 GATT 0x0012 HD Rumble 2 frames."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Optional

from .jc2_protocol import SIDE_UUIDS

log = logging.getLogger(__name__)

JC1_NEUTRAL = bytes((0x00, 0x01, 0x40, 0x40))
JC1_HF_AMP_MIN = 0x00
JC1_HF_AMP_MAX = 0xC8
JC1_LF_AMP_ZERO = 0x40

JC2_RUMBLE_MAX = 29000
JC2_HF_FREQ = 0x187
JC2_LF_FREQ = 0x112

UUID_RUMBLE_LEFT = SIDE_UUIDS["L"]["vib"]
UUID_RUMBLE_RIGHT = SIDE_UUIDS["R"]["vib"]

REPORT_ID_BT = 0x00
FRAME_LEN = 17

MIN_INTERVAL_S = 0.010
REFRESH_S = 0.036  # 12ms x 3 subframes
HOLD_S = 0.25
SILENCE_HOLD_S = 0.10
SILENCE_REFRESH_MAX = 3

# Authoritative SDL JC1 HF amplitude table (sdl_switch.c hfa[101][2])
_HFA_KEYS = (
    0, 514, 775, 921, 1096, 1303, 1550, 1843, 2192, 2606,
    3100, 3686, 4383, 5213, 6199, 7372, 7698, 8039, 8395, 8767,
    9155, 9560, 9984, 10426, 10887, 11369, 11873, 12398, 12947, 13520,
    14119, 14744, 15067, 15397, 15734, 16079, 16431, 16790, 17158, 17534,
    17918, 18310, 18711, 19121, 19540, 19967, 20405, 20851, 21308, 21775,
    22251, 22739, 23236, 23745, 24265, 24797, 25340, 25894, 26462, 27041,
    27633, 28238, 28856, 29488, 30134, 30794, 31468, 32157, 32861, 33581,
    34316, 35068, 35836, 36620, 37422, 38242, 39079, 39935, 40809, 41703,
    42616, 43549, 44503, 45477, 46473, 47491, 48531, 49593, 50679, 51789,
    52923, 54082, 55266, 56476, 57713, 58977, 60268, 61588, 62936, 64315,
    65535,
)


def decode_jc1_block(blk: bytes) -> tuple[int, int, int, int]:
    """Decode 4-byte JC1 rumble block -> (hf_freq9, hf_amp8, lf_freq7, lf_amp9)."""
    if len(blk) < 4:
        return (0, 0, 0, 0)
    b0, b1, b2, b3 = blk[0], blk[1], blk[2], blk[3]
    hf_freq = ((b1 & 0x01) << 8) | b0
    hf_amp = b1 & 0xFE
    lf_freq = b2 & 0x7F
    lf_amp = ((b2 & 0x80) << 1) | b3
    return (hf_freq, hf_amp, lf_freq, lf_amp)


def jc1_hf_amp16(hf_amp: int) -> float:
    code = max(JC1_HF_AMP_MIN, min(JC1_HF_AMP_MAX, int(hf_amp) & 0xFE))
    return float(_HFA_KEYS[code // 2])


def jc1_lf_amp16(lf_amp9: int) -> float:
    v = int(lf_amp9) & 0x1FF
    low = v & 0xFF
    mid = bool(v & 0x100)
    if low <= JC1_LF_AMP_ZERO and not mid:
        return 0.0
    step = (low - JC1_LF_AMP_ZERO) * 2 + (1 if mid else 0)
    step = max(0, min(100, step))
    return 65535.0 * step / 100.0


def encode_jc2(
    hf_amp16: float,
    lf_amp16: float,
    hf_freq: int = JC2_HF_FREQ,
    lf_freq: int = JC2_LF_FREQ,
) -> bytes:
    """Encode normalized amplitudes (0..65535) into 5-byte JC2 HD rumble payload."""
    hf = int(round(max(0.0, min(65535.0, hf_amp16)) * JC2_RUMBLE_MAX / 65535.0))
    lf = int(round(max(0.0, min(65535.0, lf_amp16)) * JC2_RUMBLE_MAX / 65535.0))
    hf_freq &= 0x3FF
    lf_freq &= 0x3FF
    return bytes((
        hf_freq & 0xFF,
        ((hf >> 4) & 0xFC) | ((hf_freq >> 8) & 0x03),
        ((hf >> 12) & 0xFF) | ((lf_freq << 4) & 0xF0),
        (lf & 0xC0) | ((lf_freq >> 4) & 0x3F),
        (lf >> 8) & 0xFF,
    ))


def decode_jc2(rumble5: bytes) -> tuple[int, int]:
    if len(rumble5) < 5:
        return (0, 0)
    hf = ((rumble5[1] & 0xFC) << 4) | ((rumble5[2] & 0x0F) << 12)
    lf = (rumble5[3] & 0xC0) | (rumble5[4] << 8)
    return (hf, lf)


_NEUTRAL_JC2 = encode_jc2(0.0, 0.0)


def neutral_jc2() -> bytes:
    return _NEUTRAL_JC2


def jc1_block_to_jc2(blk: bytes) -> Optional[bytes]:
    if len(blk) < 4:
        return None
    _hf_freq, hf_amp, _lf_freq, lf_amp = decode_jc1_block(blk)
    hf16 = jc1_hf_amp16(hf_amp)
    lf16 = jc1_lf_amp16(lf_amp)
    if hf16 <= 0 and lf16 <= 0:
        return None
    return encode_jc2(hf16, lf16, hf_freq=JC2_HF_FREQ, lf_freq=JC2_LF_FREQ)


_seq = 0
_seq_lock = threading.Lock()


def build_frame_3sub(sub0: bytes, sub1: bytes, sub2: bytes) -> bytes:
    """Build 17-byte BLE Output Report 0x01 containing 3 distinct 5-byte subframes (0..36ms)."""
    global _seq
    with _seq_lock:
        s = _seq & 0x0F
        _seq = (_seq + 1) & 0x0F
    b = bytearray(FRAME_LEN)
    b[0] = REPORT_ID_BT
    b[1] = 0x50 | s
    b[2:7] = bytes(sub0[:5]).ljust(5, b"\x00")
    b[7:12] = bytes(sub1[:5]).ljust(5, b"\x00")
    b[12:17] = bytes(sub2[:5]).ljust(5, b"\x00")
    return bytes(b)


def build_frame(rumble5: bytes) -> bytes:
    """Build 17-byte BLE Output Report 0x01 containing 3 identical 5-byte subframes."""
    sub = bytes(rumble5[:5]).ljust(5, b"\x00")
    return build_frame_3sub(sub, sub, sub)


def _default_writer(client, uuid: str, data: bytes, loop: asyncio.AbstractEventLoop) -> None:
    fut = asyncio.run_coroutine_threadsafe(
        client.write_gatt_char(uuid, data, response=False),
        loop,
    )
    fut.result(timeout=0.05)


class HdRumbleSender:
    """Streams JC1 4-byte rumble blocks to one Joy-Con 2 side over GATT 0x0012."""

    def __init__(self, side: str) -> None:
        self.side = "left" if side.lower().startswith("l") else "right"
        self._uuid = UUID_RUMBLE_LEFT if self.side == "left" else UUID_RUMBLE_RIGHT
        self._client = None
        self._evloop: Optional[asyncio.AbstractEventLoop] = None
        self._pending_3sub: Optional[tuple[bytes, bytes, bytes]] = None
        self._last_sent_3sub: Optional[tuple[bytes, bytes, bytes]] = None
        self._last_sent = b""
        self._last_time = 0.0
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._writer = _default_writer
        self.enabled = True
        self.sent = 0
        self.dropped = 0
        self.errors = 0
        self._active = b""
        self._hold_until = 0.0
        self._active_is_silence = False
        self._silence_refresh_left = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._worker,
            daemon=True,
            name=f"hd-rumble-{self.side}",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        t = self._thread
        if t is not None:
            try:
                t.join(timeout=1.0)
            except RuntimeError:
                pass
        self._thread = None

    def attach(self, client, loop: asyncio.AbstractEventLoop) -> None:
        with self._cond:
            changed = client is not self._client
            self._client = client
            self._evloop = loop
            if changed:
                self._last_sent = b""
                self._last_sent_3sub = None
            self._cond.notify_all()

    def detach(self) -> None:
        with self._cond:
            self._client = None
            self._evloop = None
            self._pending_3sub = None
            self._active = b""
            self._active_is_silence = False
            self._silence_refresh_left = 0
            self._cond.notify_all()

    def feed_block(self, blk: bytes) -> None:
        if not self.enabled or len(blk) < 4:
            return
        rumble5 = jc1_block_to_jc2(blk)
        if rumble5 is None:
            rumble5 = neutral_jc2()
        self.feed_rumble5(rumble5)

    def feed_rumble5(self, rumble5: bytes, hold_s: float = HOLD_S) -> None:
        if not self.enabled or len(rumble5) < 5:
            return
        sub = bytes(rumble5[:5])
        self.feed_subframes(sub, sub, sub, hold_s=hold_s)

    def feed_subframes(
        self,
        sub0: bytes,
        sub1: bytes,
        sub2: bytes,
        hold_s: float = HOLD_S,
    ) -> None:
        """Queue a 3-subframe (3 x 12ms) HD rumble envelope and keep refreshing sustain tail."""
        if not self.enabled or len(sub0) < 5 or len(sub1) < 5 or len(sub2) < 5:
            return
        s0, s1, s2 = bytes(sub0[:5]), bytes(sub1[:5]), bytes(sub2[:5])
        with self._cond:
            if self._pending_3sub is not None:
                self.dropped += 1
            self._pending_3sub = (s0, s1, s2)
            if s2 == _NEUTRAL_JC2:
                self._active = _NEUTRAL_JC2
                self._active_is_silence = True
                self._hold_until = time.monotonic() + SILENCE_HOLD_S
                self._silence_refresh_left = SILENCE_REFRESH_MAX
            else:
                self._active = s2
                self._active_is_silence = False
                self._hold_until = time.monotonic() + max(0.05, float(hold_s))
                self._silence_refresh_left = 0
            self._cond.notify_all()
        self.start()

    def silence(self, wait: bool = False) -> None:
        with self._cond:
            if not self._last_sent or self._last_sent == _NEUTRAL_JC2:
                return
            self._pending_3sub = (_NEUTRAL_JC2, _NEUTRAL_JC2, _NEUTRAL_JC2)
            self._active = _NEUTRAL_JC2
            self._active_is_silence = True
            self._hold_until = time.monotonic() + SILENCE_HOLD_S
            self._silence_refresh_left = SILENCE_REFRESH_MAX
            self._cond.notify_all()
        self.start()
        if wait:
            time.sleep(MIN_INTERVAL_S * 3)

    def _emit_3sub(self, subs: tuple[bytes, bytes, bytes]) -> None:
        with self._lock:
            client = self._client
            loop = self._evloop
        if client is None or loop is None:
            return
        data = build_frame_3sub(subs[0], subs[1], subs[2])
        self._writer(client, self._uuid, data, loop)

    def _worker(self) -> None:
        while not self._stop.is_set():
            payload_3sub: Optional[tuple[bytes, bytes, bytes]] = None
            with self._cond:
                now = time.monotonic()
                wait_s: Optional[float] = None
                if self._pending_3sub is not None:
                    if self._pending_3sub == self._last_sent_3sub:
                        self._pending_3sub = None
                        continue
                    elapsed = now - self._last_time
                    if elapsed < MIN_INTERVAL_S:
                        wait_s = MIN_INTERVAL_S - elapsed
                    else:
                        payload_3sub = self._pending_3sub
                        self._pending_3sub = None
                elif self._active and now < self._hold_until:
                    elapsed = now - self._last_time
                    if elapsed >= REFRESH_S:
                        if (not self._active_is_silence) or self._silence_refresh_left > 0:
                            payload_3sub = (self._active, self._active, self._active)
                            if self._active_is_silence:
                                self._silence_refresh_left -= 1
                        else:
                            self._active = b""
                            self._active_is_silence = False
                            continue
                    else:
                        wait_s = min(REFRESH_S - elapsed, self._hold_until - now)
                elif self._active and now >= self._hold_until:
                    if self._active_is_silence:
                        self._active = b""
                        self._active_is_silence = False
                        continue
                    self._active = b""
                    payload_3sub = (_NEUTRAL_JC2, _NEUTRAL_JC2, _NEUTRAL_JC2)
                else:
                    # Completely idle: sleep until woken by feed_subframes / silence / stop
                    self._cond.wait()
                    continue

                if payload_3sub is None:
                    self._cond.wait(timeout=max(0.001, wait_s or 0.001))
                    continue

            try:
                self._emit_3sub(payload_3sub)
                with self._cond:
                    self._last_sent_3sub = payload_3sub
                    self._last_sent = payload_3sub[2]
                    self._last_time = time.monotonic()
                self.sent += 1
            except Exception:
                self.errors += 1
                self._stop.wait(0.02)


_SENDERS: dict[str, HdRumbleSender] = {}
_SENDERS_LOCK = threading.Lock()


def get_sender(side: str) -> HdRumbleSender:
    key = "left" if side.lower().startswith("l") else "right"
    with _SENDERS_LOCK:
        s = _SENDERS.get(key)
        if s is None:
            s = HdRumbleSender(key)
            _SENDERS[key] = s
        return s


def attach_client(side: str, client, loop: asyncio.AbstractEventLoop) -> None:
    get_sender(side).attach(client, loop)


def detach_client(side: str) -> None:
    key = "left" if side.lower().startswith("l") else "right"
    s = _SENDERS.get(key)
    if s is not None:
        s.detach()


def stop_all_senders() -> None:
    with _SENDERS_LOCK:
        senders = list(_SENDERS.values())
    for s in senders:
        try:
            s.silence(wait=True)
        except Exception:
            pass
        s.stop()
