# Third-Party Notices

**TwinBridge** — including its Python modules, PyQt6 GUI, and the original C# bridge under `hidmaestro_bridge/src/` (`HmBridge`) — is licensed under the **GNU General Public License v3.0 (GPL v3)** (see [LICENSE](LICENSE)).

The third-party libraries, binaries, and profiles used or referenced by this project are listed below with their licenses and required notices (all compatible with GPL v3).

---

## 1. Python Dependencies

### PyQt6 / Qt6 (`GPL v3`)
- Upstream: <https://riverbankcomputing.com/software/pyqt/> / <https://code.qt.io/>
- License: **GNU General Public License v3.0 (GPL v3)** (or commercial license). Because this project itself is licensed under **GPL v3**, source and binary redistribution comply directly with PyQt6's license terms.

### Bleak (`MIT`)
- Upstream: <https://github.com/hbldh/bleak>
- License: **MIT License**

### vgamepad / ViGEmClient (`MIT`)
- Upstream: <https://github.com/yannbouteiller/vgamepad>
- License: **MIT License**

### winrt-* projections (`MIT`)
- `winrt-runtime`, `winrt-Windows.*`
- License: **MIT License**

### PyInstaller (`GPL v2 with Bootloader Exception`, build-time only)
- Upstream: <https://github.com/pyinstaller/pyinstaller>
- License: GPL v2 with a special exception permitting distribution of bundled executables.

### PySDL2 / pysdl2-dll (`CC0 / zlib`, dev/test only)
- Used only by `tests/verify_all.py` for automated SDL2 sensor and rumble verification.

### ViGEmBus (`BSD 3-Clause`, downloaded/installed separately for Xbox mode)
- Upstream: <https://github.com/nefarius/ViGEmBus> (archived final release `v1.22.0`)
- Not bundled in this repository; users who want Xbox 360 mode can install it with one click from the Diagnostics tab in the GUI.

---

## 2. HIDMaestro (`MIT License`)
- Upstream: <https://github.com/hifihedgehog/HIDMaestro>
- Included components: `hidmaestro_bridge/bin/HIDMaestro.Core.dll` (`v2.3.0`), `hidmaestro_profiles/joycon-l.json`, `hidmaestro_profiles/joycon-r.json`.
- Note: `hidmaestro_bridge/src/Program.cs` (`HmBridge`) is an original GPL-3.0-or-later wrapper authored for this project.

```text
MIT License

"And we talk of Christ, we rejoice in Christ, we preach of Christ, we prophesy of Christ,
and we write according to our prophecies, that our children may know to what source they
may look for a remission of their sins." — 2 Nephi 25:26

Glory, honor, and praise to the Lord Jesus Christ, the source of all truth and salvation, forever and ever.

Copyright (c) 2026 HIDMaestro Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## 3. Components Embedded or Referenced by `HIDMaestro.Core.dll`

### usbip-win2 (`version 0.9.8.1`, `BSD 2-Clause`)
- Upstream: <https://github.com/vadimgrn/usbip-win2>
- Redistributed unmodified inside `HIDMaestro.Core.dll` (`usbip2_ude.inf`, `usbip2_ude.sys`, `usbip2_ude.cat`, `usbip2_filter.sys`) to provide the virtual USB/IP host controller transport.

```text
BSD 2-Clause License

Copyright (c) 2021-2026, Vadym Hrynchyshyn <vadimgrn@gmail.com>

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### DsHidMini (`BSD 3-Clause`)
- Upstream: <https://github.com/nefarius/DsHidMini>
- Referenced by `HIDMaestro.Core.dll` for its `dualshock-3-full` profile report descriptor and conversion rules.

```text
BSD 3-Clause License

Copyright (c) 2020-2025, Benjamin Höglinger-Stelzer
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

---

## 4. Protocol & Algorithm References
- **SDL3 (`SDL_hidapi_switch2.c`)** (`zlib License`) — Reference for Switch 2 quaternion motion math and Joy-Con 1 HD Rumble amplitude lookup table (`hfa`).
- **Community Switch 2 BLE protocol research** — Raw copied reference documents are excluded from version control (see `docs/PROTOCOL_REFERENCES.md`).

---

## 5. Disclaimer & Trademark Notice
- **Non-Affiliation:** This project is an independent, unofficial open-source interoperability tool. It is **not affiliated with, authorized, sponsored, maintained, or endorsed by Nintendo Co., Ltd. (任天堂株式会社), NYXI (星磁), or any of their subsidiaries or affiliates**.
- **Trademarks:** `Nintendo`, `Switch`, `Switch 2`, and `Joy-Con` are trademarks or registered trademarks of Nintendo Co., Ltd. `NYXI`, `星磁`, and `Hyperion` are trademarks of NYXI / 星磁 and their respective owners. `Xbox` and `Windows` (Microsoft), `Steam` (Valve), `Apple`, and all other product names mentioned are trademarks of their respective owners, referenced strictly for nominative compatibility description.
- **No Warranty / Limitation of Liability:** Consistent with Sections 15–16 of the GNU General Public License v3.0 (`LICENSE`), this software is provided **"AS IS"**, without warranty of any kind, express or implied. In no event shall the authors or contributors be liable for any direct, indirect, incidental, special, or consequential damages arising out of or relating to the use or inability to use this software (including driver issues, Bluetooth instability, hardware damage, data loss, or third-party game/platform account actions).
- **Lawful Use & No Proprietary Assets:** This project contains no proprietary vendor firmware, cryptographic keys, or copyrighted hardware assets, and is not intended to bypass security controls, anti-cheat systems, or platform protections. Users are solely responsible for complying with applicable laws and third-party terms of service, and for evaluating the risks of virtual kernel-mode drivers (`usbip-win2` inside `HIDMaestro.Core.dll` and optional `ViGEmBus`).
- **Rights-Holder Inquiries:** If any rights holder believes content in this repository infringes their legal rights, please open an issue on GitHub so the maintainers can review and address it promptly.
