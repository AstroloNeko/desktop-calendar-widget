from __future__ import annotations

import argparse
import hashlib
import stat
import ctypes
from ctypes import wintypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from data_backup import automatic_backup
from desktop_calendar.updates.install_target import installation_target
from desktop_calendar.updates.update_state import reserve_installation


def show_error(message: str) -> None:
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, message, "桌面月历更新失败", 0x10)


def wait_for_process(pid: int, timeout_seconds: int = 90) -> None:
    if os.name != "nt":
        time.sleep(2)
        return
    SYNCHRONIZE = 0x00100000
    kernel32 = ctypes.windll.kernel32
    open_process = kernel32.OpenProcess
    open_process.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    open_process.restype = wintypes.HANDLE
    wait = kernel32.WaitForSingleObject
    wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    wait.restype = wintypes.DWORD
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    handle = open_process(SYNCHRONIZE, False, pid)
    if not handle:
        error = kernel32.GetLastError()
        if error not in (0, 87):  # ERROR_INVALID_PARAMETER: process already gone.
            raise OSError(error, "无法确认旧进程已退出，已取消更新。")
        return
    try:
        result = wait(wintypes.HANDLE(handle), timeout_seconds * 1000)
        if result == 0x00000102:  # WAIT_TIMEOUT
            raise TimeoutError("月历或修复工具尚未退出，已取消覆盖运行中的程序。")
        if result != 0:
            raise OSError("无法可靠等待旧进程退出，已取消更新。")
    finally:
        close_handle(wintypes.HANDLE(handle))


def ensure_no_calendar_instance() -> None:
    """The parent may be a repair tool; another calendar must not be ignored."""
    if os.name != "nt":
        return
    kernel32 = ctypes.windll.kernel32
    open_mutex = kernel32.OpenMutexW
    open_mutex.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    open_mutex.restype = wintypes.HANDLE
    close = kernel32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    handle = open_mutex(0x00100000, False, "Local\\DesktopCalendarWidgetV2")
    if handle:
        close(handle)
        raise RuntimeError("另一个月历实例仍在运行，更新尚未完成。请退出该实例后重试；未覆盖程序或日历数据。")
    error = kernel32.GetLastError()
    if error not in (0, 2):  # ERROR_FILE_NOT_FOUND: no named instance.
        raise OSError(error, "无法确认其他月历实例状态，已取消更新。")


def safe_extract(archive: Path, destination: Path) -> None:
    root = destination.resolve()
    with zipfile.ZipFile(archive) as package:
        for member in package.infolist():
            target = (destination / member.filename).resolve()
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise RuntimeError("更新包包含不安全的文件路径。") from exc
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise RuntimeError("更新包不能包含符号链接。")
        package.extractall(destination)


def payload_root(extracted: Path) -> Path:
    children = [item for item in extracted.iterdir() if item.name != "__MACOSX"]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return extracted


# Derived from the independently pinned v0.15.0 ZIP in release_evidence.
# Never infer ownership from Vite filenames or the installed version string.
_ASSETS = Path("resources/app/calendar/dist/assets")
_RELEASED_ASSETS = {
    "chat-BOg7lh8_.js": "8d38fe0c8429a303fa3886f124d1521953aa8d7050a8a8e750982e9507f57d67",
    "chat-Dz2aybZJ.css": "07290c6892a70668f3861a47fa3587dcde591f7e84c2b90e806d19523e35325b",
    "editor-BvaqrLcK.js": "93cfeacbff1ffe239468e16f07ce07bacbae8979b2d7aa36351faaccbbbd07db",
    "index-BLoNY45D.css": "c49345b3d4fe335ef5365a298d9c8ea138c58bf041dc40234a4e2d6fa82b0100",
    "index-CH48W3TC.js": "0828a3aa3bec739c547f937de25f444c4e0d194ffcbcee01366d3d112e2d56fc",
    "settings-DJpPrfWB.js": "89ac4257a1ac7b30408e15030f92e9867cdab7c4e6505abfde3940bedfbcb573",
    "workspace-C9tXSEZ2.css": "c7a26116a11d537dd1eb9861aa02e5f188268ffd5eade69d64f76837d56c9248",
    "workspace-CkfkD3Si.js": "20a41db804c93e0fbb8d5522785a5532119a92853fa7c29269cfe836970272ef",
}


def obsolete_assets(source: Path, destination: Path) -> set[Path]:
    incoming = source / _ASSETS
    if not incoming.is_dir():
        return set()
    folder = destination
    for part in _ASSETS.parts:
        folder /= part
        try:
            info = folder.lstat()
        except FileNotFoundError:
            return set()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("前端资源路径异常，已停止更新。")
    obsolete = set()
    for path in folder.iterdir():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("前端资源类型异常，已停止更新。")
        if (incoming / path.name).is_file():
            continue
        expected = _RELEASED_ASSETS.get(path.name)
        if not expected or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"无法确认旧资源归属，请保留并核对文件：{path.name}")
        obsolete.add(path)
    return obsolete


def copy_payload(source: Path, destination: Path, executable_name: str) -> None:
    if not (source / executable_name).is_file():
        raise RuntimeError(f"更新包中没有 {executable_name}。")
    obsolete = obsolete_assets(source, destination)
    for item in source.rglob("*"):
        relative = item.relative_to(source)
        target = destination / relative
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        last_error = None
        for _attempt in range(12):
            try:
                shutil.copy2(item, target)
                last_error = None
                break
            except OSError as exc:
                last_error = exc
                time.sleep(0.5)
        if last_error:
            raise last_error

    # A failed copy must never prune the prior bundle. Recheck under the lease.
    if obsolete_assets(source, destination) != obsolete:
        raise ValueError("更新期间前端资源发生变化，已停止清理。")
    for path in obsolete:
        path.unlink()


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--install-dir", type=Path, required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--executable", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    extracted = Path(tempfile.mkdtemp(prefix="DesktopCalendarExtract-"))
    try:
        wait_for_process(args.pid)
        ensure_no_calendar_instance()
        with reserve_installation():
            install = installation_target(args.install_dir)
            if args.executable != 'DesktopCalendar.exe':
                raise ValueError('月历更新目标程序名无效。')
            from desktop_calendar.storage.calendar_storage_lifecycle import digest
            package_hash = digest(args.archive)
            safe_extract(args.archive, extracted)
            source = payload_root(extracted)
            from desktop_calendar.updates.update_storage_guard import profile_root
            data_file = profile_root() / "calendar_data.json"
            from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
            from desktop_calendar.updates.update_storage_guard import check_directory
            from desktop_calendar.storage.calendar_sqlite_backup import create_sqlite_backup
            manager = StorageLifecycle(data_file.parent, existing_only=True)
            if install == manager.root or install in manager.root.parents or manager.root in install.parents:
                raise RuntimeError('程序安装目录与日历数据目录重叠，已拒绝覆盖。')
            with manager.lease() as lease:
                authority, sqlite = manager.update_source()
                if sqlite:
                    check_directory(source)
                if authority is not None:
                    from desktop_calendar.storage.upgrade_snapshot import create_snapshot, release_identity, verify_snapshot
                    target = release_identity(install, args.archive, source)
                    if target['sha256'] != package_hash:
                        raise RuntimeError('更新包在解压期间发生变化。')
                    snapshot = create_snapshot(manager, lease, 'update', source=release_identity(install), target=target)
                if sqlite:
                    import uuid
                    folder = data_file.parent / 'backups'
                    folder.mkdir(exist_ok=True)
                    create_sqlite_backup(authority, folder / ('before-update-'+uuid.uuid4().hex+'.dcalbackup'))
                elif authority is not None:
                    if automatic_backup(authority, reason="before-update", force=True) is None:
                        raise RuntimeError('更新前保护备份未生成，已取消安装。')
                if authority is not None:
                    saved = verify_snapshot(snapshot, manager.root)
                    if saved['source'] != release_identity(install) or manager.update_source() != (authority, sqlite):
                        raise RuntimeError('升级来源已变化，已取消安装。')
                if installation_target(args.install_dir) != install:
                    raise ValueError('月历安装目录已变化。')
                copy_payload(source, install, args.executable)
        executable = args.install_dir / args.executable
        subprocess.Popen([str(executable)], cwd=str(args.install_dir), close_fds=True)
        args.archive.unlink(missing_ok=True)
        return 0
    except Exception as exc:
        show_error(str(exc))
        return 1
    finally:
        shutil.rmtree(extracted, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
