"""Archivos que solo puede leer el usuario actual."""

import ctypes
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

_NAME_SAM_COMPATIBLE = 2


def _current_user() -> str:
    buffer = ctypes.create_unicode_buffer(512)
    size = wintypes.ULONG(len(buffer))
    if not ctypes.windll.secur32.GetUserNameExW(_NAME_SAM_COMPATIBLE, buffer, ctypes.byref(size)):
        raise OSError("no se puede obtener el usuario actual")
    return buffer.value


def write_private(path: Path, text: str) -> None:
    """Escribe `text` en un archivo accesible solo para el usuario actual.

    Los permisos se ponen con el archivo aún vacío, así el contenido nunca llega a
    estar expuesto. Lanza `OSError` si no se pueden aplicar.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    tmp.touch()
    icacls = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "icacls.exe"
    try:
        subprocess.run(  # noqa: S603
            [str(icacls), str(tmp), "/inheritance:r", "/grant:r", f"{_current_user()}:F"],
            check=True,
            capture_output=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except subprocess.SubprocessError as exc:
        tmp.unlink(missing_ok=True)
        raise OSError(f"no se pueden restringir los permisos de {path.name}") from exc
