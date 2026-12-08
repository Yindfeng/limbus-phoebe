"""Install or restore the data associated with a BepInEx preloader."""
import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import sys

import install as engine
from portable_delta import apply_delta


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
        ("default_heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
        ("parent_pid", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
        ("name", wintypes.WCHAR * wintypes.MAX_PATH),
    ]


def windows_processes():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    for function in (kernel.Process32FirstW, kernel.Process32NextW):
        function.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
        function.restype = wintypes.BOOL

    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    processes = {}
    record = ProcessEntry()
    record.size = ctypes.sizeof(record)
    try:
        if not kernel.Process32FirstW(snapshot, ctypes.byref(record)):
            raise ctypes.WinError(ctypes.get_last_error())
        while True:
            processes[record.pid] = (record.parent_pid, record.name.casefold())
            if not kernel.Process32NextW(snapshot, ctypes.byref(record)):
                status = ctypes.get_last_error()
                if status != 18:
                    raise ctypes.WinError(status)
                break
    finally:
        kernel.CloseHandle(snapshot)
    return kernel, processes


def process_image(kernel, pid):
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    )
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    process = kernel.OpenProcess(0x1000, False, pid)
    if not process:
        return None
    try:
        image = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(image))
        if kernel.QueryFullProcessImageNameW(process, 0, image, ctypes.byref(size)):
            return Path(image.value)
        return None
    finally:
        kernel.CloseHandle(process)


def check_processes(game, preloader_pid):
    kernel, processes = windows_processes()
    if preloader_pid is not None:
        current = os.getpid()
        ancestors = set()
        while current in processes and current not in ancestors:
            ancestors.add(current)
            current = processes[current][0]
        image = process_image(kernel, preloader_pid)
        if preloader_pid not in ancestors or image is None or image.resolve() != game / "LimbusCompany.exe":
            raise ValueError("Unexpected BepInEx parent process.")
    for pid, (_, name) in processes.items():
        if pid == preloader_pid:
            continue
        image = process_image(kernel, pid) if name.startswith("python") else None
        if name == "limbuscompany.exe" or "limbusskinmanager" in name or (
            image is not None and "limbusskinmanager" in str(image).casefold()
        ):
            raise ValueError("Close Limbus Company and LimbusSkinManager, then retry.")


def build_phoebe_plan(game, cache, manifest):
    acf = game.parent.parent / "appmanifest_1973530.acf"
    build = re.search(r'"buildid"\s+"(\d+)"', acf.read_text(encoding="utf-8-sig"))
    if not build or build.group(1) != manifest["steam_build"]:
        raise ValueError("The Steam build is outside the supported range.")
    entry, = manifest["visual_files"]
    relative = entry["relative_cache_path"]
    before = engine.safe_path(cache, relative).read_bytes()
    if engine.digest(before) != entry["source_sha256"]:
        raise ValueError("Restore the previous Phoebe skin and download the original bundle first.")
    delta = engine.checked_payload(entry["payload"], entry["payload_sha256"])
    after = apply_delta(before, delta)
    if engine.digest(after) != entry["target_sha256"]:
        raise ValueError("Phoebe bundle checksum mismatch.")
    return [{
        "root": "cache", "relative": relative, "kind": "phoebe_visual",
        "before": before, "after": after,
        "before_sha256": entry["source_sha256"], "after_sha256": entry["target_sha256"],
    }], []


def main():
    args = argparse.ArgumentParser()
    args.add_argument("action", choices=["install", "restore"])
    args.add_argument("--game", type=Path, default=Path(__file__).resolve().parents[3])
    args.add_argument("--cache", type=Path)
    args.add_argument("--preloader-pid", type=int)
    options = args.parse_args()
    if (options.action == "install") != (options.preloader_pid is not None):
        raise ValueError("Installation must run in the BepInEx preloader. Restore with the game closed.")
    game = options.game.resolve(strict=True)
    manifest = engine.read_json(engine.ROOT / "manifest.json")
    mod = manifest.get("mod", "Megumin")
    if mod not in {"Phoebe", "Megumin"}:
        raise ValueError("Unknown mod package.")
    engine.VERSION = manifest["version"]
    storage = engine.safe_path(game, f"BepInEx/asset-backups/{mod}")
    journal = storage / "state.json"
    state = engine.read_json(journal) if journal.is_file() else None
    cache = options.cache or (Path(state["cache"]) if state else engine.detect_cache())
    if cache is None:
        raise ValueError("Use the original Identity or E.G.O once to download its Unity cache, then restart.")
    game, cache = engine.validate_roots(game, cache)

    def guard():
        check_processes(game, options.preloader_pid)

    if state:
        engine.validate_state(state, game, cache, storage)
        if options.action == "restore":
            engine.restore_state(state, game, cache, storage, guard=guard)
            print(f"{mod}: restored the installation backup.")
            return
        if state["status"] == "installed":
            if state["version"] != engine.VERSION:
                raise ValueError("Restore the installed mod version before upgrading.")
            if all(engine.filehash(engine.target_for(row, game, cache)) == row["after_sha256"]
                   for row in state["files"]):
                print(f"{mod}: already active.")
                return
            raise ValueError("An installed file changed. Restore the backup before retrying.")
        if state["status"] not in {"restored", "rolled_back"}:
            raise ValueError("Restore the interrupted backup before retrying.")
    elif options.action == "restore":
        print(f"{mod}: no BepInEx installation was recorded.")
        return

    guard()
    if mod == "Phoebe":
        plan, warnings = build_phoebe_plan(game, cache, manifest)
    else:
        plan, warnings, _ = engine.make_plan(game, cache)
    if state:
        import uuid
        archive = storage.with_name(f"{storage.name}-restored-{uuid.uuid4().hex}")
        storage.rename(archive)
    engine.install_plan(plan, game, cache, storage, guard=guard)
    for warning in warnings:
        print(warning)
    print(f"{mod}: applied {len(plan)} verified resource changes.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
