from __future__ import annotations

import logging
from typing import Any

from py_clob_client_v2.client import ClobClient
from py_clob_client_v2.clob_types import ApiCreds, AssetType, BalanceAllowanceParams, BookParams, MarketOrderArgs, OrderArgs, OrderType as ClobOrderType, TradeParams

from config.settings import settings
from core.models.market import Market, OrderBook, TopHolder
from utils.retry import async_retry

logger = logging.getLogger(__name__)



def _get_public_client() -> ClobClient:
    """Instancia el cliente CLOB público (lectura sin auth)."""
    return ClobClient(
        host=settings.polymarket_clob_url or "https://clob.polymarket.com",
        chain_id=137,  # Polygon mainnet
    )


def _get_auth_client() -> ClobClient:
    """Instancia el cliente CLOB autenticado con proxy wallet (signature_type=2).

    Polymarket opera via proxy wallets (Gnosis Safe 1-of-1). El funder es
    el EOA derivado de la private key. Los fondos depositados via UI van
    al proxy, que es donde el CLOB lee balance y allowances.
    """
    if not settings.polymarket_private_key:
        raise RuntimeError("POLYMARKET_PRIVATE_KEY not configured. Add it to your .env file.")
    if not settings.polymarket_api_key:
        raise RuntimeError("POLYMARKET_API_KEY not configured. Add it to your .env file.")
    if not settings.polymarket_funder:
        raise RuntimeError("POLYMARKET_FUNDER not configured. Add the Gnosis Safe address from Polymarket UI to your .env file.")
    creds = ApiCreds(
        api_key=settings.polymarket_api_key,
        api_secret=settings.polymarket_api_secret,
        api_passphrase=settings.polymarket_api_passphrase,
    )
    return ClobClient(
        host=settings.polymarket_clob_url or "https://clob.polymarket.com",
        key=settings.polymarket_private_key,
        chain_id=137,  # Polygon mainnet
        creds=creds,
        signature_type=2,   # proxy wallet (Gnosis Safe de Polymarket UI)
        funder=settings.polymarket_funder,  # Safe address — distinto al EOA
    )


# --- Lectura de mercados (sin auth, público) ---

@async_retry(max_attempts=3, delay_seconds=1.0)
async def get_active_markets(
    limit: int = 20,
    min_volume_24h: float = 5000,
) -> list[dict[str, Any]]:
    """Obtiene los mercados activos con mayor volumen."""
    client = _get_public_client()
    markets = client.get_markets()
    active = [
        m for m in markets.get("data", [])
        if m.get("active") and float(m.get("volume", 0)) >= min_volume_24h
    ]
    return sorted(active, key=lambda m: float(m.get("volume", 0)), reverse=True)[:limit]


@async_retry(max_attempts=3, delay_seconds=1.0)
async def get_order_book(market_id: str) -> OrderBook:
    """Snapshot del order book para un contrato."""
    client = _get_public_client()
    book = client.get_order_book(token_id=market_id)

    # py-clob-client devuelve OrderBookSummary (objeto con atributos, no dict)
    raw_bids = getattr(book, "bids", None) or []
    raw_asks = getattr(book, "asks", None) or []

    def _price(entry) -> float:
        return float(getattr(entry, "price", None) or entry.get("price", 0))

    def _size(entry) -> float:
        return float(getattr(entry, "size", None) or entry.get("size", 0))

    best_bid = _price(raw_bids[0]) if raw_bids else 0.0
    best_ask = _price(raw_asks[0]) if raw_asks else 1.0
    bid_depth = sum(_size(b) for b in raw_bids)
    ask_depth = sum(_size(a) for a in raw_asks)

    return OrderBook(
        market_id=market_id,
        best_bid=best_bid,
        best_ask=best_ask,
        bid_depth_usdc=bid_depth,
        ask_depth_usdc=ask_depth,
    )


async def get_clob_price(market_id: str) -> OrderBook:
    """Obtiene bid/ask/spread via get_prices (mismo método que el scanner).

    Más fiable que get_order_book para mercados de sampling — devuelve el precio
    real de la mejor orden en lugar de profundidad del book (que puede estar vacío).
    """
    client = _get_public_client()
    buy_params = [{"token_id": market_id, "side": "BUY"}]
    sell_params = [{"token_id": market_id, "side": "SELL"}]

    try:
        buys = client.get_prices(buy_params)
        bid = float(buys.get(market_id, {}).get("BUY") or 0)
    except Exception:
        bid = 0.0

    try:
        sells = client.get_prices(sell_params)
        ask_raw = sells.get(market_id, {}).get("SELL")
        ask = float(ask_raw) if ask_raw else bid
    except Exception:
        ask = bid

    if bid == 0.0 and ask == 0.0:
        raise ValueError(f"No orderbook data available for market {market_id[:16]} — skipping tick")

    return OrderBook(
        market_id=market_id,
        best_bid=bid,
        best_ask=ask,
        bid_depth_usdc=0.0,
        ask_depth_usdc=0.0,
    )


@async_retry(max_attempts=3, delay_seconds=1.0)
async def get_top_holders(market_id: str, top_n: int = 10) -> list[TopHolder]:
    """Obtiene los mayores tenedores (whales) de un contrato."""
    client = _get_public_client()
    try:
        # get_trades devuelve los trades recientes del mercado
        # Agregamos por maker_address para identificar whales activos
        trades_raw = client.get_trades(TradeParams(market=market_id))
        trades = trades_raw if isinstance(trades_raw, list) else trades_raw.get("data", [])

        # Agregar por dirección para detectar posiciones grandes
        positions: dict[str, dict] = {}
        for t in trades[:200]:  # últimos 200 trades
            addr = t.get("maker_address") or t.get("taker_address", "unknown")
            side = t.get("side", "BUY")
            size = float(t.get("size", 0))
            if addr not in positions:
                positions[addr] = {"yes_size": 0.0, "no_size": 0.0}
            if side == "BUY":
                positions[addr]["yes_size"] += size
            else:
                positions[addr]["no_size"] += size

        # Ordenar por tamaño total de posición
        ranked = sorted(
            positions.items(),
            key=lambda x: x[1]["yes_size"] + x[1]["no_size"],
            reverse=True,
        )[:top_n]

        holders = []
        for addr, pos in ranked:
            direction = "YES" if pos["yes_size"] >= pos["no_size"] else "NO"
            position_usdc = max(pos["yes_size"], pos["no_size"])
            holders.append(TopHolder(
                address=addr,
                position_usdc=position_usdc,
                direction=direction,
                historical_pnl=None,
                is_profitable_whale=position_usdc > 10_000,
            ))
        return holders
    except Exception as e:
        logger.warning("Could not fetch top holders for %s: %s", market_id, e)
        return []


# --- Balance de wallet (requiere auth) ---

async def get_balance() -> float:
    """Retorna el balance USDC disponible en la wallet de Polymarket.

    Usa el cliente autenticado — requiere POLYMARKET_API_KEY configurada.
    Retorna float en USDC.
    """
    client = _get_auth_client()
    params = BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
    result = client.get_balance_allowance(params=params)
    raw = float(result.get("balance", 0) or 0)
    # USDC tiene 6 decimales — 1000001 → 1.000001 USDC
    return raw / 1_000_000 if raw > 1000 else raw


async def get_token_balance(token_id: str) -> float:
    """Retorna el número real de contratos que tenemos de un token condicional.

    Consulta el balance on-chain del token — fuente de verdad para sells.
    Los contratos tienen 6 decimales igual que USDC.

    Args:
        token_id: ID del token YES o NO en Polymarket.

    Returns:
        Número de contratos (float).
    """
    client = _get_auth_client()
    params = BalanceAllowanceParams(asset_type=AssetType.CONDITIONAL, token_id=token_id)
    result = client.get_balance_allowance(params=params)
    raw = float(result.get("balance", 0) or 0)
    return raw / 1_000_000 if raw > 1000 else raw


# --- Ejecución de órdenes (requiere auth) ---

@async_retry(max_attempts=2, delay_seconds=1.0)
async def place_limit_order(
    market_id: str,
    side: str,                      # "BUY" | "SELL"
    price: float,
    size: float,
    order_type: str = "GTD",
    expiration: int | None = None,  # Unix timestamp — requerido para GTD
) -> dict[str, Any]:
    """Coloca una orden en Polymarket — GTD (limit) o FOK (market).

    GTD: limit order que expira en LIMIT_ORDER_EXPIRY_SECONDS — no queda colgada.
    FOK: market order via create_market_order — usa amount en USDC directamente.
         El path create_order+FOK falla porque maker=tokens×price tiene decimales
         arbitrarios. create_market_order pasa USDC como maker → siempre ≤2dp.
    """
    client = _get_auth_client()

    if order_type == "FOK":
        # FOK según dirección:
        # BUY:  create_market_order con amount=USDC — el maker paga USDC, recibe contratos
        # SELL: create_order con size=contratos   — el maker entrega contratos, recibe USDC
        #       create_market_order para SELL pasa USDC como maker amount, pero Polymarket
        #       espera contratos en el lado vendedor → fill=0 silencioso.
        if side == "BUY":
            amount_usdc = round(size * price, 2)
            market_args = MarketOrderArgs(
                token_id=market_id,
                amount=amount_usdc,
                side=side,
                price=price,
            )
            order = client.create_market_order(market_args)
            result = client.post_order(order, order_type=ClobOrderType.FOK)
            logger.info(
                "Order placed: market=%s side=BUY price=%.4f amount_usdc=%.2f type=FOK",
                market_id, price, amount_usdc,
            )
        else:  # SELL FOK
            # V2: SELL market order usa create_market_order con amount=contratos (shares).
            # El allowance se aprueba antes para que el exchange pueda transferir los tokens.
            approve_params = BalanceAllowanceParams(
                asset_type=AssetType.CONDITIONAL,
                token_id=market_id,
            )
            client.update_balance_allowance(params=approve_params)
            logger.info("Allowance approved for conditional token=%s", market_id[:16])

            market_args = MarketOrderArgs(
                token_id=market_id,
                amount=size,   # SELL: amount = contratos a vender (no USDC)
                side=side,
                price=price,
            )
            order = client.create_market_order(market_args)
            result = client.post_order(order, order_type=ClobOrderType.FOK)
            logger.info(
                "Order placed: market=%s side=SELL price=%.3f size=%.2f type=FOK",
                market_id, price, size,
            )
        return result

    clob_type = {
        "GTC": ClobOrderType.GTC,
        "GTD": ClobOrderType.GTD,
    }.get(order_type, ClobOrderType.GTD)

    if side == "SELL":
        approve_params = BalanceAllowanceParams(
            asset_type=AssetType.CONDITIONAL,
            token_id=market_id,
        )
        client.update_balance_allowance(params=approve_params)
        logger.info("Allowance approved for conditional token=%s", market_id[:16])

    order_args = OrderArgs(
        token_id=market_id,
        price=price,
        size=size,
        side=side,
        expiration=expiration or 0,
    )
    order = client.create_order(order_args)
    result = client.post_order(order, order_type=clob_type)
    logger.info(
        "Order placed: market=%s side=%s price=%.4f size=%.2f type=%s expiry=%s",
        market_id, side, price, size, order_type, expiration,
    )
    return result


async def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancela una orden abierta."""
    client = _get_auth_client()
    return client.cancel(order_id=order_id)


async def get_open_orders(market_id: str | None = None) -> list[dict]:
    """Obtiene órdenes abiertas, opcionalmente filtradas por mercado."""
    from py_clob_client_v2.clob_types import OpenOrderParams
    client = _get_auth_client()
    params = OpenOrderParams(market=market_id) if market_id else None
    return client.get_orders(params=params).get("data", [])


async def get_order_fill(asset_id: str) -> dict | None:
    """Busca el fill CONFIRMED más reciente para un asset_id dado.

    Retorna el dict del trade si está CONFIRMED, None si no hay fill.
    Se usa para verificar que una orden GTD se ejecutó realmente.
    """
    from py_clob_client_v2.client import TradeParams
    client = _get_auth_client()
    trades = client.get_trades(params=TradeParams(asset_id=asset_id))
    data = trades.get("data", trades) if isinstance(trades, dict) else trades
    for t in data:
        if t.get("status") == "CONFIRMED" and t.get("asset_id") == asset_id:
            return t
    return None
