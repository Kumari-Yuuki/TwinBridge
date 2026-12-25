# HIDMaestro Bridge Directory

This directory contains the .NET 10 user-mode bridge used by **Joy-Con 1 (`--mode joycon1`)** emulation (`VID 057E / PID 2006 & 2007`):

- `src/HmBridge.csproj` & `src/Program.cs` — **Original `GPL-3.0-or-later`** C# TCP bridge wrapping `HIDMaestro.Core`.
- `bin/HmBridge.dll`, `bin/HmBridge.exe`, `bin/HmBridge.deps.json`, `bin/HmBridge.runtimeconfig.json` — Compiled output of `src/HmBridge.csproj`.
- `bin/HIDMaestro.Core.dll` — Upstream [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro) core library (`v2.3.0`), licensed under the **MIT License** (embeds `usbip-win2` under **BSD 2-Clause**; see [../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)).

## Rebuilding `HmBridge`
Requires the **.NET 10 SDK** (Windows x64):

```powershell
dotnet build -c Release -o hidmaestro_bridge/buildout hidmaestro_bridge/src/HmBridge.csproj
Copy-Item hidmaestro_bridge/buildout/HmBridge.* hidmaestro_bridge/bin/ -Force
Remove-Item hidmaestro_bridge/buildout -Recurse -Force
```

## Runtime Requirements
- Windows 10/11 x64 with **Administrator** privileges when creating virtual USB/IP Joy-Con 1 devices.
- **.NET 10 Runtime** installed on the system, bundled in `<repo>/.dotnet/`, or specified via `HYPERION_DOTNET_PATH` in `.env`.
- Matching descriptor profiles in `../hidmaestro_profiles/` (`joycon-l.json` and `joycon-r.json`, MIT License from HIDMaestro), or overridden via `HYPERION_PROFILES_DIR`.
- Local TCP port defaults to `3250` and can be overridden via `HYPERION_HMBRIDGE_PORT` or `--port`.
