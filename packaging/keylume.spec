# PyInstaller: dos ejecutables en modo onedir.
#
# KeyLume.exe (app) y keylume.exe (CLI) no pueden compartir carpeta: Windows no
# distingue mayúsculas en los nombres de archivo. El CLI va en la subcarpeta `cli`.
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

root = Path(SPECPATH).parent
version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
numbers = tuple(int(n) for n in version.split(".")[:3]) + (0,)
icon = str(root / "src" / "keylume" / "assets" / "keylume.ico")


def version_info(description, filename):
    strings = {
        "CompanyName": "KeyLume",
        "FileDescription": description,
        "FileVersion": version,
        "OriginalFilename": filename,
        "ProductName": "KeyLume",
        "ProductVersion": version,
    }
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(*s) for s in strings.items()])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )


app = Analysis(
    [str(root / "packaging" / "app_entry.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(root / "src" / "keylume" / "assets"), "keylume/assets"),
        (str(root / "src" / "keylume" / "ui" / "web"), "keylume/ui/web"),
        *copy_metadata("keylume"),
    ],
    hiddenimports=["pystray._win32"],
)
app_exe = EXE(
    PYZ(app.pure),
    app.scripts,
    exclude_binaries=True,
    name="KeyLume",
    console=False,
    icon=icon,
    version=version_info("KeyLume", "KeyLume.exe"),
)
COLLECT(app_exe, app.binaries, app.datas, name="KeyLume")

cli = Analysis(
    [str(root / "packaging" / "cli_entry.py")],
    pathex=[str(root / "src")],
    datas=copy_metadata("keylume"),
    excludes=["tkinter", "PIL", "fastapi", "uvicorn", "pystray"],
)
cli_exe = EXE(
    PYZ(cli.pure),
    cli.scripts,
    exclude_binaries=True,
    name="keylume",
    console=True,
    icon=icon,
    version=version_info("KeyLume CLI", "keylume.exe"),
)
COLLECT(cli_exe, cli.binaries, cli.datas, name="keylume-cli")
