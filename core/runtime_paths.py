"""Frozen-safe runtime path and HIDMaestro asset resolution."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional

from .env_config import env_path


def is_frozen() -> bool:
    """Return True when running from a PyInstaller-frozen executable."""
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Return writable base application directory (exe dir when frozen, repo root otherwise)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def config_path() -> Path:
    """Return default config.json path (honors HYPERION_CONFIG_PATH)."""
    override = env_path("HYPERION_CONFIG_PATH")
    if override is not None:
        return override
    return app_dir() / "config.json"


def log_path() -> Path:
    """Return debug log path (honors HYPERION_LOG_PATH)."""
    override = env_path("HYPERION_LOG_PATH")
    if override is not None:
        return override
    return app_dir() / "hyperion3_debug.log"


def search_roots(extra_root: Optional[Path] = None) -> list[Path]:
    """Return deduplicated candidate directories for bundled assets."""
    candidates: list[Path] = []
    if extra_root is not None:
        try:
            candidates.append(Path(extra_root).resolve())
        except Exception:
            pass

    base = app_dir()
    candidates.append(base)

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        try:
            candidates.append(Path(meipass).resolve())
        except Exception:
            pass

    candidates.append(base.parent)
    candidates.append(base.parent.parent)

    seen: set[Path] = set()
    ordered: list[Path] = []
    for p in candidates:
        if p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered


def resolve_hidmaestro_assets(project_root: Optional[Path] = None) -> tuple[str, str, str, str]:
    """Locate .NET 10 runtime, HmBridge binaries, and Joy-Con 1 descriptor profiles.

    Returns (dotnet_exe, hm_dll, bin_dir, profiles_dir).
    """
    roots = search_roots(project_root)

    dotnet_exe: Optional[str] = None
    env_dotnet = env_path("HYPERION_DOTNET_PATH")
    if env_dotnet is not None:
        if env_dotnet.is_file():
            dotnet_exe = str(env_dotnet)
        elif (env_dotnet / "dotnet.exe").is_file():
            dotnet_exe = str(env_dotnet / "dotnet.exe")
    if not dotnet_exe:
        for r in roots:
            cand = r / ".dotnet" / "dotnet.exe"
            if cand.exists():
                dotnet_exe = str(cand)
                break
    if not dotnet_exe:
        pf_dir = os.environ.get("ProgramFiles")
        sys_dotnet = (Path(pf_dir) if pf_dir else Path("C:", os.sep, "Program Files")) / "dotnet" / "dotnet.exe"
        if sys_dotnet.exists():
            dotnet_exe = str(sys_dotnet)
        else:
            which_dotnet = shutil.which("dotnet")
            if which_dotnet:
                dotnet_exe = which_dotnet
    if not dotnet_exe:
        raise FileNotFoundError("未找到 .NET 10 运行时 (.dotnet\\dotnet.exe 或系统 dotnet)")

    bin_dir: Optional[Path] = None
    hm_dll: Optional[Path] = None
    env_hm = env_path("HYPERION_HMBRIDGE_DIR")
    if env_hm is not None:
        hm = env_hm / "HmBridge.dll"
        core = env_hm / "HIDMaestro.Core.dll"
        if hm.exists() and core.exists():
            bin_dir = env_hm
            hm_dll = hm
    if bin_dir is None or hm_dll is None:
        for r in roots:
            bd = r / "hidmaestro_bridge" / "bin"
            hm = bd / "HmBridge.dll"
            core = bd / "HIDMaestro.Core.dll"
            if hm.exists() and core.exists():
                bin_dir = bd
                hm_dll = hm
                break
    if bin_dir is None or hm_dll is None:
        raise FileNotFoundError(f"缺少 HmBridge 组件 (搜索路径: {[str(r) for r in roots]})")

    profiles_dir: Optional[Path] = None
    env_profiles = env_path("HYPERION_PROFILES_DIR")
    if env_profiles is not None:
        if (env_profiles / "joycon-l.json").exists() and (env_profiles / "joycon-r.json").exists():
            profiles_dir = env_profiles
    if profiles_dir is None:
        for r in roots:
            pd = r / "hidmaestro_profiles"
            if (pd / "joycon-l.json").exists() and (pd / "joycon-r.json").exists():
                profiles_dir = pd
                break
    if profiles_dir is None:
        raise FileNotFoundError(f"缺少 joycon-l.json / joycon-r.json (搜索路径: {[str(r) for r in roots]})")

    return dotnet_exe, str(hm_dll), str(bin_dir), str(profiles_dir)
