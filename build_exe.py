"""Build standalone Windows Administrator executable dist/Hyperion3PC/Hyperion3PC.exe."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.env_config import env_bool, env_path, load_dotenv


def _copy_tree(src: Path, dst: Path) -> None:
    if not src.exists():
        raise FileNotFoundError(f"缺少打包依赖目录: {src}")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Build Hyperion3PC standalone Windows executable")
    parser.add_argument("--distpath", default=str(ROOT / "dist"), help="PyInstaller 输出目录 (默认 dist/)")
    parser.add_argument("--workpath", default=str(ROOT / "build"), help="PyInstaller 临时构建目录 (默认 build/)")
    parser.add_argument("--skip-dotnet", action="store_true", help="不打包内置 .NET 10 运行时，依赖系统安装的 dotnet")
    parser.add_argument("--dotnet-dir", default=None, help="自定义内置 .NET 运行时目录")
    parser.add_argument("--zip", action="store_true", help="打包完成后同时生成 Hyperion3PC-win-x64.zip 发行压缩包")
    args = parser.parse_args()

    from PyQt6.QtWidgets import QApplication

    # 1. Generate multi-resolution application .ico
    _app = QApplication.instance() or QApplication([])
    from gui.steam_theme import save_app_ico

    ico_path = ROOT / "assets" / "hyperion3.ico"
    save_app_ico(ico_path)
    print(f"[Build] 生成图标: {ico_path}")

    # 2. Run PyInstaller on Hyperion3PC.spec
    dist_root = Path(args.distpath).resolve()
    work_root = Path(args.workpath).resolve()
    spec_path = ROOT / "Hyperion3PC.spec"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(dist_root),
        "--workpath",
        str(work_root),
        str(spec_path),
    ]
    print(f"[Build] 执行 PyInstaller: {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=str(ROOT))
    if proc.returncode != 0:
        print(f"[Build] PyInstaller 失败，退出码 {proc.returncode}")
        return proc.returncode

    # 3. Copy external runtime dependencies beside Hyperion3PC.exe
    dist_dir = dist_root / "Hyperion3PC"
    if not (dist_dir / "Hyperion3PC.exe").exists():
        print(f"[Build] 未找到输出可执行文件: {dist_dir / 'Hyperion3PC.exe'}")
        return 1

    print("[Build] 复制 HIDMaestro 与 Profiles...")
    _copy_tree(ROOT / "hidmaestro_bridge" / "bin", dist_dir / "hidmaestro_bridge" / "bin")
    _copy_tree(ROOT / "hidmaestro_profiles", dist_dir / "hidmaestro_profiles")
    for notice_name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        src_notice = ROOT / notice_name
        if src_notice.exists():
            shutil.copy2(src_notice, dist_dir / notice_name)

    skip_dotnet = args.skip_dotnet or env_bool("HYPERION_BUILD_SKIP_DOTNET", False)
    if skip_dotnet:
        print("[Build] 已跳过内置 .NET 运行时拷贝（目标机器需安装系统 .NET 10）。")
    else:
        dotnet_src = Path(args.dotnet_dir).expanduser() if args.dotnet_dir else env_path("HYPERION_DOTNET_DIR")
        if dotnet_src is None:
            dotnet_src = ROOT / ".dotnet"
        if dotnet_src.exists():
            print(f"[Build] 复制内置 .NET 运行时: {dotnet_src}")
            _copy_tree(dotnet_src, dist_dir / ".dotnet")
        else:
            print(
                f"[Build][警告] 未找到 .NET 运行时目录 ({dotnet_src})，已跳过拷贝；"
                "生成的 Hyperion3PC.exe 将依赖系统安装的 .NET 10 或 HYPERION_DOTNET_PATH。"
            )

    print(f"[Build] 打包完成: {dist_dir / 'Hyperion3PC.exe'}")
    if args.zip:
        archive_base = dist_root / "Hyperion3PC-win-x64"
        zip_path = Path(shutil.make_archive(str(archive_base), "zip", root_dir=str(dist_root), base_dir="Hyperion3PC"))
        print(f"[Build] 已生成发行压缩包: {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
