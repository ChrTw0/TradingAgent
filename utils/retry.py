from __future__ import annotations

import asyncio
import functools
import logging
from typing import Callable, Type

logger = logging.getLogger(__name__)


def _is_not_retryable(exc: Exception) -> bool:
    """Detecta errores que no deben reintentarse (ej. 404 Not Found)."""
    status = getattr(exc, "status_code", None)
    if status == 404:
        return True
    # PolyApiException incluye el status en el mensaje
    if "404" in str(exc) and "not found" in str(exc).lower():
        return True
    if "No orderbook exists" in str(exc):
        return True
    return False


def async_retry(
    max_attempts: int = 3,
    delay_seconds: float = 1.0,
    backoff_factor: float = 2.0,
    exceptions: tuple[Type[Exception], ...] = (Exception,),
) -> Callable:
    """Decorador async con reintentos y backoff exponencial.

    Args:
        max_attempts:   Número máximo de intentos (incluye el primero).
        delay_seconds:  Espera inicial entre reintentos.
        backoff_factor: Multiplicador del delay en cada reintento.
        exceptions:     Excepciones que disparan el reintento.

    Errores 404 / "no orderbook" no se reintentan — son errores permanentes.

    Ejemplo:
        @async_retry(max_attempts=3, exceptions=(aiohttp.ClientError,))
        async def fetch_data(url: str) -> dict: ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            delay = delay_seconds
            last_exc: Exception | None = None

            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    # No reintentar errores permanentes (404, recurso no existe)
                    if _is_not_retryable(exc):
                        logger.warning("%s — non-retryable error: %s", func.__name__, exc)
                        raise
                    if attempt == max_attempts:
                        break
                    logger.warning(
                        "%s failed (attempt %d/%d): %s — retrying in %.1fs",
                        func.__name__, attempt, max_attempts, exc, delay,
                    )
                    await asyncio.sleep(delay)
                    delay *= backoff_factor

            logger.error("%s failed after %d attempts: %s", func.__name__, max_attempts, last_exc)
            raise last_exc  # type: ignore[misc]

        return wrapper
    return decorator
