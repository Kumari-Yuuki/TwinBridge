"""Zero-dependency .env file loader and typed environment variable helpers."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional


def _default_app_dir() -> Path:
    if bool(getattr(sys, "frozen", False)):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _strip_inline_comment(val: str) -> str:
    """Strip unquoted inline `# ...` comments while keeping `#` inside quotes."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(val):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or val[idx - 1].isspace():
                return val[:idx].rstrip()
    return val.strip()


def _unquote(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        inner = s[1:-1]
        if s[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return s


def load_dotenv(env_file: Optional[Path] = None, override: bool = False) -> Optional[Path]:
    """Load KEY=VALUE pairs from the first existing `.env` candidate into `os.environ`.

    Search order:
      1. Explicit `env_file` argument (if provided)
      2. `HYPERION_ENV_FILE` environment variable (if set)
      3. `<app_dir>/.env`
      4. `<cwd>/.env`
    """
    candidates: list[Path] = []
    if env_file is not None:
        candidates.append(Path(env_file))
    else:
        env_override = os.environ.get("HYPERION_ENV_FILE", "").strip()
        if env_override:
            candidates.append(Path(env_override))
        base = _default_app_dir()
        candidates.append(base / ".env")
        cwd_env = Path.cwd() / ".env"
        if cwd_env != base / ".env":
            candidates.append(cwd_env)

    target: Optional[Path] = None
    for cand in candidates:
        try:
            if cand.is_file():
                target = cand
                break
        except OSError:
            continue

    if target is None:
        return None

    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError:
        return None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") and "=" in line:
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not key or any(c.isspace() for c in key):
            continue
        val = _unquote(_strip_inline_comment(raw_val))
        if override or key not in os.environ:
            os.environ[key] = val
    return target


def env_str(name: str, default: str = "") -> str:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip()


def env_path(name: str) -> Optional[Path]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    return Path(raw).expanduser()


def env_int(
    name: str,
    default: int,
    lo: Optional[int] = None,
    hi: Optional[int] = None,
) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
    except ValueError:
        return default
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    return val


def env_float(
    name: str,
    default: float,
    lo: Optional[float] = None,
    hi: Optional[float] = None,
) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
    except ValueError:
        return default
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    return val


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    norm = raw.strip().lower()
    if norm in ("1", "true", "yes", "on"):
        return True
    if norm in ("0", "false", "no", "off"):
        return False
    return default
