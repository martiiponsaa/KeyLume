"""Detecta SteelSeries GG y lo abre en segundo plano si está cerrado."""

import ctypes
import os
import re
import subprocess
import sys
import winreg
from collections.abc import Iterator
from ctypes import wintypes
from enum import Enum
from pathlib import Path

_UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SteelSeries GG"
# También cuenta el instalador de GG: mientras se actualiza no hay que abrirlo.
_PROCESS = re.compile(r"steelseriesgg([\d.]+setup)?\.exe", re.IGNORECASE)
_SNAPSHOT_PROCESSES = 0x2
_INVALID_HANDLE = ctypes.c_void_p(-1).value


class GGStatus(Enum):
    RUNNING = "running"
    LAUNCHED = "launched"
    NOT_INSTALLED = "not_installed"


class _ProcessEntry(ctypes.Structure):
    _fields_ = (
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    )


def process_names() -> Iterator[str]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for function in (kernel32.Process32FirstW, kernel32.Process32NextW):
        function.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    snapshot = kernel32.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0)
    if snapshot == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = _ProcessEntry(dwSize=ctypes.sizeof(_ProcessEntry))
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            yield entry.szExeFile
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)


def is_running() -> bool:
    return any(_PROCESS.fullmatch(name) for name in process_names())


def find_executable() -> Path | None:
    """Ruta de GG según su registro de instalación (HKLM: solo lo escribe un administrador)."""
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "SteelSeries"
        / "GG"
        / "SteelSeriesGG.exe"
    ]
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _UNINSTALL_KEY) as key:
            candidates.insert(0, Path(str(winreg.QueryValueEx(key, "DisplayIcon")[0])))
    except OSError:
        pass
    return next(
        (p for p in candidates if p.name.lower() == "steelseriesgg.exe" and p.is_file()), None
    )


def launch(executable: Path) -> None:
    """El mismo comando con el que GG se inicia con Windows: `-auto=true` evita la ventana."""
    data = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SteelSeries" / "GG"
    bundle: str | None = getattr(sys, "_MEIPASS", None)
    # PyInstaller antepone su carpeta al buscar DLL y los procesos hijos lo heredan.
    if bundle is not None:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        subprocess.Popen(  # noqa: S603
            [str(executable), f"-dataPath={data}", "-dbEnv=production", "-auto=true"],
            cwd=executable.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    finally:
        if bundle is not None:
            ctypes.windll.kernel32.SetDllDirectoryW(bundle)


def ensure_running() -> GGStatus:
    """Abre GG si hace falta, sin esperar a que esté listo. Puede lanzar `OSError`."""
    if is_running():
        return GGStatus.RUNNING
    executable = find_executable()
    if executable is None:
        return GGStatus.NOT_INSTALLED
    launch(executable)
    return GGStatus.LAUNCHED
