"""Filtros de seguridad de la API local."""

import secrets
from collections.abc import Callable, Mapping

LOOPBACK = "127.0.0.1"


class RateLimiter:
    """Cubo de fichas: ráfagas de `burst` y `per_second` peticiones sostenidas."""

    def __init__(
        self, clock: Callable[[], float], per_second: float = 50, burst: int = 100
    ) -> None:
        self._clock = clock
        self._rate = per_second
        self._burst = float(burst)
        self._tokens = float(burst)
        self._last = clock()

    def allow(self) -> bool:
        now = self._clock()
        self._tokens = min(self._burst, self._tokens + (now - self._last) * self._rate)
        self._last = now
        if self._tokens < 1:
            return False
        self._tokens -= 1
        return True


def rejection(
    headers: Mapping[str, str], port: int, token: str, limiter: RateLimiter
) -> tuple[int, str] | None:
    """Motivo para rechazar una petición, o `None` si puede pasar.

    `Host` frena el DNS rebinding y `Origin` cualquier petición hecha por una web:
    ningún cliente legítimo es un navegador.
    """
    if headers.get("host", "").lower() not in (f"{LOOPBACK}:{port}", f"localhost:{port}"):
        return 403, "Host no permitido"
    if "origin" in headers:
        return 403, "Origin no permitido"
    expected = f"Bearer {token}".encode()
    if not secrets.compare_digest(headers.get("authorization", "").encode(), expected):
        return 401, "Token no válido"
    if not limiter.allow():
        return 429, "Demasiadas peticiones"
    return None
