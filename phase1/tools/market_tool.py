from __future__ import annotations

from langchain_core.tools import tool

from infrastructure.market.polymarket import get_clob_price, get_active_markets
from infrastructure.market.coingecko import get_macro_prices
from core.models.market import OrderBook


@tool
async def get_market_data(market_id: str) -> dict:
    """Obtiene datos de precio de un contrato específico de Polymarket.

    Usa este tool para analizar la microestructura de mercado:
    probabilidad implícita y spread bid-ask real del CLOB.

    NOTA: Este mercado proviene de CLOB sampling markets (rewards activos).
    La liquidez es garantizada por market makers incentivados — un spread bajo
    confirma que el mercado está activo y ejecutable.

    Args:
        market_id: Token ID del contrato en Polymarket.

    Returns:
        Dict con: best_bid, best_ask, spread, mid_price, implied_probability_yes,
                  liquidity_note (explicación sobre la fuente de liquidez).
    """
    book: OrderBook = await get_clob_price(market_id)
    spread = book.spread
    if spread <= 0.05:
        liquidity_status = "LIQUID — spread tight, market makers active (CLOB sampling rewards program)"
    elif spread <= 0.15:
        liquidity_status = "MODERATE — spread acceptable, some market maker activity"
    else:
        liquidity_status = "THIN — spread wide, limited market maker activity"

    return {
        "best_bid": book.best_bid,
        "best_ask": book.best_ask,
        "spread": round(spread, 4),
        "mid_price": book.mid_price,
        "implied_probability_yes": book.mid_price,
        "liquidity_status": liquidity_status,
    }


@tool
async def get_macro_context() -> dict:
    """Obtiene precios macro actuales de BTC, ETH y SOL.

    Usa este tool para obtener contexto macro relevante antes de
    analizar contratos relacionados con criptomonedas o mercados financieros.

    Returns:
        Dict con precios en USD: {"BTC": float, "ETH": float, "SOL": float}
    """
    return await get_macro_prices()


@tool
async def list_active_markets(min_volume_24h: float = 5000, limit: int = 20) -> list[dict]:
    """Lista los mercados activos de Polymarket con mayor volumen.

    Usa este tool al inicio del ciclo para seleccionar qué mercados analizar.

    Args:
        min_volume_24h: Volumen mínimo en USDC en las últimas 24h.
        limit:          Número máximo de mercados a retornar.

    Returns:
        Lista de mercados ordenados por volumen descendente.
    """
    return await get_active_markets(limit=limit, min_volume_24h=min_volume_24h)
