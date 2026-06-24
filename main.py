"""Entry point del pipeline real de TradingAgent.

Uso:
    conda activate tradingagent
    cd proyecto
    python main.py

Antes de correr, verifica que el setup esté listo:
    python scripts/setup_verify.py

ADVERTENCIAS:
    - Este script ejecuta trades REALES con fondos USDC en Polymarket (Polygon mainnet).
    - Asegúrate de haber corrido setup_verify.py y de que todo esté en ✓.
    - El pipeline corre en loop continuo hasta que lo detengas con Ctrl+C.
    - Ctrl+C detiene el pipeline de forma segura ENTRE ciclos.
      Si lo interrumpes DURANTE un ciclo activo, las órdenes GTD expirarán
      solas en 60 segundos — no quedan órdenes colgadas permanentemente.
    - Si se cae la red durante un ciclo, el pipeline reintenta automáticamente
      (3 intentos con backoff). Si falla igual, el ciclo se marca como FAILED
      y el pipeline continúa con el siguiente candidato.
    - MAX_TRADES_PER_DAY=3 y MAX_POSITION_USDC=5 USDC por trade en fase inicial.
"""
from __future__ import annotations

import asyncio
import logging
import sys

from config.settings import settings
from core.models.regime import RegimeMultipliers
from orchestrator.pipeline import run_pipeline
from bot.main import start_bot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("output/pipeline.log", encoding="utf-8"),
    ],
)

logger = logging.getLogger(__name__)

_WARNINGS = """
╔══════════════════════════════════════════════════════╗
║         ADVERTENCIAS — LEE ANTES DE CONTINUAR       ║
╠══════════════════════════════════════════════════════╣
║  • Trades REALES con USDC en Polygon mainnet         ║
║  • Límites activos: MAX 5 USDC/trade · MAX 3/día     ║
║  • Ctrl+C detiene el pipeline entre ciclos           ║
║    (órdenes activas expiran solas en 60 segundos)    ║
║  • Verifica setup antes: python scripts/setup_verify ║
╚══════════════════════════════════════════════════════╝
"""


def _confirm_start(portfolio_usdc: float) -> bool:
    """Muestra advertencias y pide confirmación explícita antes de arrancar."""
    print(_WARNINGS)
    print(f"  Portfolio configurado: {portfolio_usdc:.2f} USDC")
    print()
    try:
        answer = input("  ¿Confirmas iniciar el pipeline? [s/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("s", "si", "sí", "y", "yes")


async def _get_live_balance(fallback: float) -> float:
    """Obtiene el balance real de Polymarket al arrancar."""
    try:
        from infrastructure.market.polymarket import get_balance
        return await get_balance()
    except Exception as e:
        logger.warning("No se pudo obtener balance real (%s) — usando fallback %.2f USDC", e, fallback)
        return fallback


def main() -> None:
    portfolio_usdc = settings.portfolio_usdc
    fee_rate = settings.polymarket_fee_rate

    if portfolio_usdc <= 0:
        logger.error("PORTFOLIO_USDC no configurado o <= 0. Agrega PORTFOLIO_USDC a tu .env")
        sys.exit(1)

    if not _confirm_start(portfolio_usdc):
        print("  Cancelado.")
        sys.exit(0)

    live_portfolio_usdc = asyncio.run(_get_live_balance(portfolio_usdc))

    logger.info("=" * 55)
    logger.info("  TradingAgent — Polymarket Pipeline")
    logger.info("  Portfolio: %.2f USDC | Fee rate: %.4f", live_portfolio_usdc, fee_rate)
    logger.info("=" * 55)

    async def _run() -> None:
        await asyncio.gather(
            run_pipeline(
                portfolio_usdc=live_portfolio_usdc,
                fee_rate=fee_rate,
                multipliers=RegimeMultipliers(),
            ),
            start_bot(),
        )

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        logger.info("")
        logger.info("Pipeline detenido por el usuario (Ctrl+C).")
        logger.info("Las órdenes GTD activas expirarán en máximo 60 segundos.")
        logger.info("Revisa output/pipeline.log para el historial completo.")
        sys.exit(0)


if __name__ == "__main__":
    main()
