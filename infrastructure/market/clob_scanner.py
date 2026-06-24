"""Cliente CLOB para scanning de mercados líquidos.

Responsabilidad única: obtener mercados con liquidez real del CLOB de Polymarket,
usando get_sampling_simplified_markets + get_prices bulk.

No contiene lógica de filtrado ni scoring — eso pertenece a phase0.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, UTC
from typing import Any

from py_clob_client_v2.client import ClobClient
from py_clob_client_v2.clob_types import BookParams

from config.settings import settings
from config.constants import CLOB_SCAN_BATCH_SIZE, CLOB_SCAN_MAX_MARKETS, POLYMARKET_CHAIN_ID

logger = logging.getLogger(__name__)

_DEFAULT_GAMMA_URL = "https://gamma-api.polymarket.com"


@dataclass
class ClobMarketEntry:
    """Mercado con precios reales del CLOB listo para scoring."""
    condition_id: str
    token_id_yes: str
    token_id_no: str
    bid: float          # mejor bid del CLOB (BUY side)
    ask: float          # mejor ask del CLOB (SELL side)
    spread: float       # ask - bid
    yes_price: float    # mid price = (bid + ask) / 2
    # Metadata de Gamma (puede ser None si el cruce falla)
    question: str = ""
    volume_24h: float = 0.0
    liquidity: float = 0.0
    resolution_date: datetime | None = None
    tags: list[str] | None = None

    def __post_init__(self):
        if self.tags is None:
            self.tags = []


def _get_clob_client() -> ClobClient:
    return ClobClient(
        host=settings.polymarket_clob_url or "https://clob.polymarket.com",
        chain_id=POLYMARKET_CHAIN_ID,
    )


def _fetch_sampling_tokens(
    start_cursor: str = "MA==",
) -> tuple[list[tuple[str, str, str, float]], str]:
    """Retorna una página de (condition_id, token_id_yes, token_id_no, yes_price) y el next_cursor.

    Fetch de una sola página por llamada — el caller decide cuándo avanzar.
    Esto permite que el pipeline rote por todos los mercados ciclo a ciclo
    en lugar de procesar los mismos ~4600 tokens en cada scan.

    Returns:
        (tokens, next_cursor) — next_cursor="LTE=" indica última página (reiniciar con "MA==").
    """
    client = _get_clob_client()
    result = []

    raw = client.get_sampling_simplified_markets(next_cursor=start_cursor)
    page_data = raw if isinstance(raw, list) else raw.get("data", [])
    next_cursor = raw.get("next_cursor", "LTE=") if isinstance(raw, dict) else "LTE="

    for m in page_data:
        if not m.get("accepting_orders") or m.get("closed"):
            continue
        tokens = m.get("tokens", [])
        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        no_token = next((t for t in tokens if t.get("outcome") == "No"), None)
        if not yes_token or not no_token:
            continue
        cid = m.get("condition_id", "")
        if not cid:
            continue
        result.append((
            cid,
            str(yes_token["token_id"]),
            str(no_token["token_id"]),
            float(yes_token.get("price", 0.5)),
        ))

    logger.info(
        "CLOB sampling page | cursor=%s | mercados=%d | next_cursor=%s",
        start_cursor, len(result), next_cursor,
    )
    return result, next_cursor


def _fetch_prices_bulk(token_ids: list[str]) -> dict[str, dict[str, float]]:
    """Retorna {token_id: {bid, ask, spread}} para una lista de token IDs.

    Usa get_prices con BookParams en batches — una sola llamada por batch
    en lugar de get_order_book individual (~200ms cada uno).
    """
    client = _get_clob_client()
    result: dict[str, dict[str, float]] = {}

    for i in range(0, len(token_ids), CLOB_SCAN_BATCH_SIZE):
        batch = token_ids[i:i + CLOB_SCAN_BATCH_SIZE]
        buy_params = [{"token_id": tid, "side": "BUY"} for tid in batch]
        sell_params = [{"token_id": tid, "side": "SELL"} for tid in batch]

        try:
            buys = client.get_prices(buy_params)
        except Exception as e:
            logger.warning("get_prices BUY batch %d failed: %s", i, e)
            buys = {}
        try:
            sells = client.get_prices(sell_params)
        except Exception as e:
            logger.warning("get_prices SELL batch %d failed: %s", i, e)
            sells = {}

        for tid in batch:
            bid = float(buys.get(tid, {}).get("BUY", 0) or 0)
            ask = float(sells.get(tid, {}).get("SELL", 1) or 1)
            result[tid] = {
                "bid": bid,
                "ask": ask,
                "spread": ask - bid,
            }

    return result


async def _fetch_clob_metadata(condition_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Obtiene metadata de mercados directamente del CLOB via get_market(condition_id).

    El CLOB tiene question, end_date_iso, tags y descripción completa.
    Mucho más fiable que Gamma para estos mercados de sampling.
    Procesa secuencialmente en batches con un cliente compartido para evitar
    saturar el CLOB (que no tolera 999 conexiones simultáneas).
    """
    import asyncio

    result: dict[str, dict[str, Any]] = {}
    client = _get_clob_client()  # cliente compartido, una sola instancia
    BATCH = 5  # requests simultáneos máximos al CLOB
    sem = asyncio.Semaphore(BATCH)

    def _get_market_sync(cid: str) -> dict | None:
        try:
            m = client.get_market(condition_id=cid)
            if not m or m.get("closed"):
                return None
            raw_tags = m.get("tags") or []
            tags = [str(t) for t in raw_tags if t]
            return {
                "question": m.get("question", ""),
                "end_date": m.get("end_date_iso") or m.get("endDate"),
                "tags": tags,
            }
        except Exception as e:
            logger.debug("CLOB get_market failed for %s: %s", cid[:20], e)
            return None

    async def _fetch_one(cid: str) -> None:
        async with sem:
            loop = asyncio.get_event_loop()
            meta = await loop.run_in_executor(None, _get_market_sync, cid)
            if meta:
                result[cid] = meta

    await asyncio.gather(*[_fetch_one(cid) for cid in condition_ids])
    logger.info("CLOB metadata: %d/%d condition_ids resueltos", len(result), len(condition_ids))
    return result


async def fetch_clob_markets(start_cursor: str = "MA==") -> tuple[list[ClobMarketEntry], str]:
    """Punto de entrada principal — retorna una página de mercados líquidos con metadata completa.

    Flujo:
      1. get_sampling_simplified_markets (1 página desde start_cursor) → tokens activos
      2. get_prices bulk (BUY+SELL) → spread real del CLOB
      3. get_market(condition_id) → question, end_date_iso, tags (fuente: CLOB)

    Args:
        start_cursor: Cursor de paginación. "MA==" = primera página. "LTE=" = reiniciar.

    Returns:
        (entries, next_cursor) — next_cursor="LTE=" indica que se llegó al final del catálogo.
    """
    import asyncio

    # Reinicio automático si el caller pasó "LTE=" (última página ya consumida)
    if start_cursor == "LTE=":
        start_cursor = "MA=="

    # 1. Una página de tokens activos del CLOB
    tokens, next_cursor = _fetch_sampling_tokens(start_cursor)
    if not tokens:
        logger.warning("No se encontraron sampling markets activos en cursor=%s", start_cursor)
        return [], next_cursor

    # 2. Precios bulk y metadata en paralelo
    token_ids_yes = [t[1] for t in tokens]
    condition_ids = [t[0] for t in tokens]

    prices_task = asyncio.get_event_loop().run_in_executor(None, _fetch_prices_bulk, token_ids_yes)
    metadata_task = _fetch_clob_metadata(condition_ids)

    prices, metadata = await asyncio.gather(prices_task, metadata_task)
    logger.info("CLOB prices fetched for %d tokens", len(prices))

    # 3. Combinar
    entries: list[ClobMarketEntry] = []
    for cid, tid_yes, tid_no, clob_price in tokens:
        price_data = prices.get(tid_yes, {})
        bid = price_data.get("bid", 0.0)
        ask = price_data.get("ask", 1.0)
        spread = price_data.get("spread", 1.0)
        mid = (bid + ask) / 2 if bid > 0 and ask < 1 else clob_price

        meta = metadata.get(cid, {})
        if not meta:
            continue  # sin metadata no podemos analizar el mercado

        end_date = None
        raw_end = meta.get("end_date")
        if raw_end:
            try:
                end_date = datetime.fromisoformat(raw_end.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                pass

        entries.append(ClobMarketEntry(
            condition_id=cid,
            token_id_yes=tid_yes,
            token_id_no=tid_no,
            bid=bid,
            ask=ask,
            spread=spread,
            yes_price=mid,
            question=meta.get("question", ""),
            volume_24h=0.0,   # CLOB no expone volume_24h — filtro desactivado en scanner
            liquidity=0.0,    # CLOB no expone liquidity — rewards activos garantizan MM
            resolution_date=end_date,
            tags=meta.get("tags", []),
        ))

    logger.info("fetch_clob_markets done: %d entries | next_cursor=%s", len(entries), next_cursor)
    return entries, next_cursor
