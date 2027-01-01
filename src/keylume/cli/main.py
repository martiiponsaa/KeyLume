"""Comando `keylume`. Importa lo mínimo: tiene que arrancar rápido desde scripts."""

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

import httpx

from keylume import __version__
from keylume.config.paths import AppPaths


class CliError(Exception):
    """Error que se enseña tal cual, sin traza."""


def _percent(text: str) -> float:
    try:
        value = float(text.removesuffix("%"))
    except ValueError:
        value = -1
    if not 0 <= value <= 100:
        raise argparse.ArgumentTypeError("debe ser un número entre 0 y 100")
    return value


def _minutes(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not 0 < value <= 1440:
        raise argparse.ArgumentTypeError("deben ser minutos, más de 0 y hasta 1440")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="keylume", description="Controla KeyLume.")
    parser.add_argument("--version", action="version", version=f"keylume {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    progress = commands.add_parser("progress", help="muestra una barra de progreso")
    what = progress.add_mutually_exclusive_group(required=True)
    what.add_argument("value", nargs="?", type=_percent, help="porcentaje, de 0 a 100")
    what.add_argument("--clear", action="store_true", help="quita la barra")
    progress.add_argument("--source", help="quién informa, por ejemplo blender")

    pomodoro = commands.add_parser("pomodoro", help="controla el Pomodoro")
    pomodoro.add_argument("action", choices=("toggle", "reset"))

    timer = commands.add_parser("timer", help="cuenta atrás en las teclas F")
    what = timer.add_mutually_exclusive_group(required=True)
    what.add_argument("minutes", nargs="?", type=_minutes, help="duración en minutos")
    what.add_argument("--toggle", action="store_true", help="pausa o reanuda")
    what.add_argument("--cancel", action="store_true", help="la quita")

    for name, text in (("enable", "activa un módulo"), ("disable", "desactiva un módulo")):
        commands.add_parser(name, help=text).add_argument("module")
    commands.add_parser("status", help="muestra el estado de la app")
    commands.add_parser("pause", help="deja de pintar el teclado")
    commands.add_parser("resume", help="vuelve a pintar el teclado")
    commands.add_parser("reload", help="vuelve a leer la configuración")
    return parser


def _connect(paths: AppPaths) -> httpx.Client:
    try:
        info = json.loads(paths.api_info.read_text(encoding="utf-8"))
        port, token = int(info["port"]), str(info["token"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CliError("KeyLume no está en ejecución (o tiene la API desactivada).") from exc
    return httpx.Client(
        base_url=f"http://127.0.0.1:{port}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=5,
        trust_env=False,
    )


def _send(client: httpx.Client, method: str, path: str, **kwargs: Any) -> Any:
    try:
        response = client.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        raise CliError("KeyLume no responde. ¿Está en ejecución?") from exc
    if response.is_error:
        try:
            detail = response.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {response.status_code}"
        if not isinstance(detail, str):
            detail = "; ".join(str(item.get("msg", item)) for item in detail)
        raise CliError(detail)
    return response.json() if response.content else None


def _print_status(status: dict[str, Any]) -> None:
    backend = status["backend"]
    print(f"KeyLume {status['version']}{' (en pausa)' if status['paused'] else ''}")
    print(f"{backend['name']}: {'conectado' if backend['connected'] else 'sin conexión'}")
    if not status["keymap_calibrated"]:
        print("Mapa de teclas: aproximado, sin calibrar")
    names = {"running": "activo", "stopped": "inactivo", "failed": "ha fallado"}
    for module in status["modules"]:
        print(f"  {module['id']:<10} {names[module['state']]}")


def run(args: argparse.Namespace, client: httpx.Client) -> int:
    match args.command:
        case "progress" if args.clear:
            params = {"source": args.source} if args.source else {}
            _send(client, "DELETE", "/v1/progress", params=params)
        case "progress":
            body = {"value": args.value, "source": args.source or "default"}
            _send(client, "POST", "/v1/progress", json=body)
        case "pomodoro":
            _send(client, "POST", f"/v1/pomodoro/{args.action}")
        case "timer" if args.toggle or args.cancel:
            _send(client, "POST", f"/v1/timer/{'toggle' if args.toggle else 'cancel'}")
        case "timer":
            _send(client, "POST", "/v1/timer", json={"minutes": args.minutes})
        case "enable" | "disable":
            _send(client, "POST", f"/v1/modules/{args.module}/{args.command}")
        case "pause" | "resume":
            _send(client, "POST", f"/v1/{args.command}")
        case "status":
            _print_status(_send(client, "GET", "/v1/status"))
        case "reload":
            problems = _send(client, "POST", "/v1/reload")["problems"]
            for problem in problems:
                print(f"Aviso: {problem}", file=sys.stderr)
            return 1 if problems else 0
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with _connect(AppPaths.resolve()) as client:
            return run(args, client)
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
