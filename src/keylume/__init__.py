"""KeyLume: el teclado RGB por tecla como pantalla de estado."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("keylume")
except PackageNotFoundError:  # ejecutado sin instalar
    __version__ = "0.0.0"
