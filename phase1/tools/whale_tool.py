from __future__ import annotations

from langchain_core.tools import tool

from infrastructure.market.polymarket import get_top_holders
from core.models.market import TopHolder


@tool
async def get_top_holders_tool(market_id: str, top_n: int = 10) -> list[dict]:
    """Obtiene los mayores tenedores (whales) de un contrato de Polymarket.

    Usa este tool para detectar señales de comportamiento de ballenas:
    - ¿Las whales rentables están comprando YES o NO?
    - ¿Hay concentración anómala en un lado del mercado?
    - ¿El dinero inteligente contradice la narrativa de noticias?

    Insight: cuando whales con PnL histórico positivo toman posición
    contraria a la narrativa dominante → señal de alerta importante.

    Args:
        market_id: Token ID del contrato en Polymarket.
        top_n:     Número de top holders a retornar (default 10).

    Returns:
        Lista de dicts con: address, position_usdc, direction,
                            historical_pnl, is_profitable_whale.
    """
    holders: list[TopHolder] = await get_top_holders(market_id=market_id, top_n=top_n)

    result = []
    for h in holders:
        result.append({
            "address": h.address,
            "position_usdc": h.position_usdc,
            "direction": h.direction,
            "historical_pnl": h.historical_pnl,
            "is_profitable_whale": h.is_profitable_whale,
        })

    # Resumen agregado útil para el agente
    yes_whales = [h for h in holders if h.direction == "YES" and h.is_profitable_whale]
    no_whales = [h for h in holders if h.direction == "NO" and h.is_profitable_whale]

    return {  # type: ignore[return-value]
        "holders": result,
        "profitable_whales_yes": len(yes_whales),
        "profitable_whales_no": len(no_whales),
        "whale_signal": "YES" if len(yes_whales) > len(no_whales) else "NO" if len(no_whales) > len(yes_whales) else "NEUTRAL",
    }
