from __future__ import annotations

import argparse
from contextlib import ExitStack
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


# Derived from the pinned release ZIPs. Identical files are listed only once.
# Never infer ownership from Vite filenames or the installed version string.
_ASSETS = Path("resources/app/calendar/dist/assets")
_RELEASED_ASSETS = {
    # v0.18.0 ZIP 737fe077e58b7a5bf026ddd2a557043063ae373220b9ecdeed19563cd4207fc7
    "chat-B_4kep65.js": "717043611d2527f2d065db138611fadf30c7f0729e77060ddd16088ac4fe8256",
    "editor-D-xeZ7sW.js": "fbb8a7681dadff5f64884d4b03149631178155a620a40fcf7b7702b79c0f289f",
    "index-Cldaf_r7.css": "2ae70f7d17641f60e48866d7e06c2a171db085c5c5e9bfa43b40df0d738f93e7",
    "index-H6UZTE4E.js": "fbce458bb0bd8d3814f3014d395a7d79280494c966883e8027f93f3610c47daf",
    "settings-DlOkEa03.css": "0ce1d572b193ecc0b7660cadc71ec76784987bc42e6ba907d237f349475e2a61",
    "settings-ihkWV8ky.js": "9305a17ef44fd851302c171e03fd27e3ca6b144c22e176adc9abd111c870a398",
    "time-desktop-editor-BrCDzims.js": "f987c3506d42eb265d09131717df5c00ce89cdbd8dfd69ed86aabeaf320703a4",
    "time-desktop-editor-CgrT8bLw.css": "c960ab48818ebb72095c044fcf68bc7e0bf32d2d788c6454af25994e04630f57",
    "time-desktop-grid-BexnlRk2.css": "29db3694f723f789a93c7aa30361d03505b77fc0a2df528f1c99bbc5e0447f5c",
    "time-desktop-grid-DSi3UlTf.js": "57d05be5704239773f99cbabc10183043bef324708f5468193e0fce56abb2f57",
    "workspace-BTl0Df-g.js": "ca0b9a20baef16137895801b27306fe2cd1543a9a93f08b6f50ecbb32a5f8c41",
    "workspace-D5QiX_ye.css": "e6776ab2266d3d6c0d163dfc5af3f928ce300bdf396a9e1897190f79c39d3d14",
    # v0.17.0 ZIP 2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa
    "chat-gsXlHcrI.js": "d207b02e70f7f421937f28c6a237613230f50f4a6e82e90fcefe070e5d11a238",
    "editor-CU2rLR19.js": "7bed274fc8f0ab3a22d725b1c4db1298c90cbdd21e63c75a043737469e28d106",
    "index-94c-BklF.js": "6b8d9ad0822c5a935bb778d4136362b4fe5830952e3739a188d31e24f3357018",
    "index-BvKsZhne.css": "5380d6d109f206688ca0916f716931de66741fcc55ca358778fa37f78fec259c",
    "settings-DxG4qJEP.js": "50e5897d254f1aab81fd55004e7bfe40de40dac57f9bc056b268e783de1be000",
    "workspace-BM8zgyqX.js": "edef2d8597a7d683ea8ef683558447555d6b115c41364bb688cf02fccfb341ff",
    "workspace-BOfqE5WK.css": "9cc83a28152882aed17fa3ea4edd0e801434919d6c6249dc0ac59a3909f8c842",
    # v0.15.0 ZIP pinned in release_evidence
    "chat-BOg7lh8_.js": "8d38fe0c8429a303fa3886f124d1521953aa8d7050a8a8e750982e9507f57d67",
    "chat-Dz2aybZJ.css": "07290c6892a70668f3861a47fa3587dcde591f7e84c2b90e806d19523e35325b",
    "editor-BvaqrLcK.js": "93cfeacbff1ffe239468e16f07ce07bacbae8979b2d7aa36351faaccbbbd07db",
    "index-BLoNY45D.css": "c49345b3d4fe335ef5365a298d9c8ea138c58bf041dc40234a4e2d6fa82b0100",
    "index-CH48W3TC.js": "0828a3aa3bec739c547f937de25f444c4e0d194ffcbcee01366d3d112e2d56fc",
    "settings-DJpPrfWB.js": "89ac4257a1ac7b30408e15030f92e9867cdab7c4e6505abfde3940bedfbcb573",
    "workspace-C9tXSEZ2.css": "c7a26116a11d537dd1eb9861aa02e5f188268ffd5eade69d64f76837d56c9248",
    "workspace-CkfkD3Si.js": "20a41db804c93e0fbb8d5522785a5532119a92853fa7c29269cfe836970272ef",
    # v0.16.0 ZIP 86210939d1b6058a42ee562199b1fa9dbc638f2886a6f7e3420fb260bbffa215
    "chat-CF4p_qd9.css": "644d65344ca3e73144cef1985e3eee4c55b9b8edf96fcd0fd91f06ee92695538",
    "chat-Dxabe6dv.js": "fa748527d466a7b8c6bffe411c7e1746d7026e84e7f5bcc07fe743e449d3cce8",
    "editor-Be5Gfz7T.js": "f94c35ef823e9b1cbd7318fe3dbcfc0bc8086461954d27af2558afb76e7161a7",
    "index-BM9vQV1J.css": "8d31ecbb431225664d853fb650be7ebc0510faaa79209db4e02d55aa89974e79",
    "index-otc20zsc.js": "4f681f2aad68ca88b0fb2a4373aa6471d9f0351e8528ffbef26b26cf43dbe9ca",
    "settings-Bh58ZXgq.css": "1144e015b7d3cd8a159c5caa20ebb525d69f4483088286f21a1ee261fb95c40c",
    "settings-BsZDAY7r.js": "9a9b950dd7be74b13b3261598558c91a779ac099639f8e682ed2dbe98d3aa5ec",
    "workspace-BFrk84GU.css": "af3ee9124f06a406250f268db934422ec5f6a20f02ef15bb55c2f4ac088b333e",
    "workspace-WgMqFN3T.js": "9b5be50f7999c31799c46a93b9024f1db15624239413532a07103c85215b4509",
    # v0.16.1 ZIP 25089ec9319cd76826f94ac5270937459c0f56ded870580f784652a87a65a0fd
    "chat-Bu7_ag3b.js": "18fd4d482390f5e1054ff637b09273a1200b25a6e4e268c68f7e4ae2c6d227fc",
    "editor-BGspT0WL.js": "c4babd0672cc11ec61a2b415b9b86cb897f46bdfda6cb57e5ed1bc75c5304268",
    "index-Cf5VpXzJ.js": "2f6b9296ca3a034dab4f342caaf786f917b8e96a651e5b8c6992a14c62a83637",
    "settings-Er3F5XIs.css": "9e32d995abd59b47420a175b991cc75cfa32b5ab41333e3fae2fabf79097383e",
    "settings-dPFbXAfU.js": "27b0733fa47cf94bf2a7b750084d5f7bf70cdeac752f0bb85733dd844270f2e4",
    "workspace-BPGi5zh4.js": "fbb2d14069ef5938049f73566a3b35dc8bcb1f6881ba6462ca14a098c985b4e8",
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



def _guard_tool_files(source: Path, destination: Path, stack: ExitStack) -> None:
    # An open writable image blocks Windows CreateProcess, including the bootloader
    # before any Python mutex check. Keep it open through the entire copy.
    incoming = source / 'dcal'
    if not incoming.is_dir():
        return
    root = destination / 'dcal'
    try:
        info = root.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('dcal 目录异常，已取消更新。')
    try:
        image = incoming / 'dcal.exe'
        for item in sorted(incoming.rglob('*'), key=lambda p: (p != image, len(p.parts))):
            target = root / item.relative_to(incoming)
            try:
                info = target.lstat()
            except FileNotFoundError:
                continue
            if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('dcal 路径异常，已取消更新。')
            if item.is_dir() and stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or item.is_dir():
                raise ValueError('dcal 文件类型异常，已取消更新。')
            if target == root / 'dcal.exe':
                stack.enter_context(target.open('r+b'))
            else:
                with target.open('r+b'):
                    pass
    except OSError as exc:
        raise RuntimeError('无法覆盖 dcal，请关闭使用它的 MCP 宿主和命令行工具，检查目录权限后重试。') from exc


def copy_payload(source: Path, destination: Path, executable_name: str) -> None:
    if not (source / executable_name).is_file():
        raise RuntimeError(f"更新包中没有 {executable_name}。")
    obsolete = obsolete_assets(source, destination)
    with ExitStack() as stack:
        _guard_tool_files(source, destination, stack)
        _copy_checked(source, destination, obsolete)


def _copy_checked(source: Path, destination: Path, obsolete: set[Path]) -> None:
    # Publish the entry point last on first install, when there is no image to guard.
    image = source / 'dcal' / 'dcal.exe'
    for item in sorted(source.rglob("*"), key=lambda p: p == image):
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
            from desktop_calendar.updates.update_storage_guard import check_directory, check_archive
            from desktop_calendar.storage.calendar_sqlite_backup import create_sqlite_backup
            manager = StorageLifecycle(data_file.parent, existing_only=True)
            if install == manager.root or install in manager.root.parents or manager.root in install.parents:
                raise RuntimeError('程序安装目录与日历数据目录重叠，已拒绝覆盖。')
            with manager.lease() as lease:
                authority, sqlite = manager.update_source()
                time_schema = manager._read().get('operation') == 'time_upgrade'
                if sqlite:
                    check_archive(args.archive,manager.root)
                    check_directory(source,time_schema=time_schema)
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
                    create_sqlite_backup(authority, folder / ('before-update-'+uuid.uuid4().hex+'.dcalbackup'),
                                         time_schema=time_schema)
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
