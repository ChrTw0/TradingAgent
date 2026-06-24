"""Script de verificaciÃ³n de setup para producciÃ³n.

Verifica en orden:
    1. Variables de entorno configuradas (.env)
    2. Conectividad al CLOB pÃºblico (sin auth)
    3. AutenticaciÃ³n con API keys de Polymarket
    4. Balance USDC disponible en la wallet
    5. Allowance USDC aprobado para el contrato CTF Exchange

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/setup_verify.py

No envÃ­a Ã³rdenes ni modifica ningÃºn estado.
"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings


def _ok(msg: str) -> None:
    print(f"  âœ“  {msg}")


def _fail(msg: str) -> None:
    print(f"  âœ—  {msg}")


def _warn(msg: str) -> None:
    print(f"  âš   {msg}")


def _section(title: str) -> None:
    print(f"\n{'â”€' * 55}")
    print(f"  {title}")
    print(f"{'â”€' * 55}")


# ---------------------------------------------------------------------------
# 1. Variables de entorno
# ---------------------------------------------------------------------------

def check_env() -> bool:
    _section("1. Variables de entorno")
    ok = True

    required = {
        "POLYMARKET_PRIVATE_KEY":    settings.polymarket_private_key,
        "POLYMARKET_API_KEY":        settings.polymarket_api_key,
        "POLYMARKET_API_SECRET":     settings.polymarket_api_secret,
        "POLYMARKET_API_PASSPHRASE": settings.polymarket_api_passphrase,
    }
    optional = {
        "POLYMARKET_CLOB_URL":       settings.polymarket_clob_url,
        "GEMINI_API_KEY":            settings.gemini_api_key,
    }

    for name, val in required.items():
        if val:
            _ok(f"{name} configurada")
        else:
            _fail(f"{name} â€” FALTA (requerida para trading)")
            ok = False

    for name, val in optional.items():
        if val:
            _ok(f"{name} configurada")
        else:
            _warn(f"{name} â€” no configurada (opcional)")

    return ok


# ---------------------------------------------------------------------------
# 2. Conectividad CLOB pÃºblico
# ---------------------------------------------------------------------------

async def check_public_clob() -> bool:
    _section("2. Conectividad CLOB pÃºblico (sin auth)")
    try:
        from py_clob_client_v2.client import ClobClient
        client = ClobClient(
            host=settings.polymarket_clob_url or "https://clob.polymarket.com",
            chain_id=137,
        )
        # Llamada mÃ­nima: obtener un mercado de prueba
        markets = client.get_sampling_simplified_markets(next_cursor="MA==")
        count = len(markets.get("data", []))
        _ok(f"CLOB pÃºblico responde â€” {count} mercados en primera pÃ¡gina")
        return True
    except Exception as e:
        _fail(f"CLOB pÃºblico no responde: {e}")
        return False


# ---------------------------------------------------------------------------
# 3. AutenticaciÃ³n con API keys
# ---------------------------------------------------------------------------

async def check_auth() -> bool:
    _section("3. AutenticaciÃ³n con API keys")
    if not all([settings.polymarket_private_key, settings.polymarket_api_key, settings.polymarket_api_secret, settings.polymarket_api_passphrase]):
        _warn("Skipping â€” faltan API keys o private key (ver secciÃ³n 1)")
        return False
    try:
        from py_clob_client_v2.client import ClobClient
        from py_clob_client_v2.clob_types import ApiCreds
        creds = ApiCreds(
            api_key=settings.polymarket_api_key,
            api_secret=settings.polymarket_api_secret,
            api_passphrase=settings.polymarket_api_passphrase,
        )
        client = ClobClient(
            host=settings.polymarket_clob_url or "https://clob.polymarket.com",
            key=settings.polymarket_private_key,
            chain_id=137,
            creds=creds,
        )
        # Verificar que las keys son vÃ¡lidas intentando leer Ã³rdenes abiertas
        client.get_orders()
        _ok("API keys vÃ¡lidas â€” autenticaciÃ³n exitosa")
        return True
    except Exception as e:
        _fail(f"AutenticaciÃ³n fallida: {e}")
        return False


# ---------------------------------------------------------------------------
# 4. Balance USDC
# ---------------------------------------------------------------------------

async def check_balance() -> bool:
    _section("4. Balance USDC en wallet")
    if not all([settings.polymarket_private_key, settings.polymarket_api_key, settings.polymarket_api_secret, settings.polymarket_api_passphrase]):
        _warn("Skipping â€” faltan API keys o private key")
        return False
    try:
        from py_clob_client_v2.client import ClobClient
        from py_clob_client_v2.clob_types import ApiCreds
        creds = ApiCreds(
            api_key=settings.polymarket_api_key,
            api_secret=settings.polymarket_api_secret,
            api_passphrase=settings.polymarket_api_passphrase,
        )
        from eth_account import Account
        from py_clob_client_v2.clob_types import BalanceAllowanceParams, AssetType
        eoa = Account.from_key(settings.polymarket_private_key).address
        client = ClobClient(
            host=settings.polymarket_clob_url or "https://clob.polymarket.com",
            key=settings.polymarket_private_key,
            chain_id=137,
            creds=creds,
            signature_type=2,
            funder=eoa,
        )
        result = client.get_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
        print(f"  Raw response: {result}")

        raw_balance = float(result.get("balance", 0) or 0)
        # USDC 6 decimales: 1000001 â†’ 1.000001
        balance = raw_balance / 1_000_000 if raw_balance > 1000 else raw_balance
        allowances = result.get("allowances", {})
        has_allowance = any(int(v) > 0 for v in allowances.values())

        if balance > 0:
            _ok(f"Balance: {balance:.2f} USDC disponibles")
        else:
            _warn(f"Balance: {balance:.2f} USDC â€” deposita desde Polymarket UI")

        if has_allowance:
            _ok("Allowances aprobados para contratos CTF")
        else:
            _warn("Allowance: 0 â€” necesitas aprobar el contrato CTF Exchange")

        return balance > 0
    except Exception as e:
        _fail(f"No se pudo leer balance: {e}")
        return False


# ---------------------------------------------------------------------------
# 5. Resumen final
# ---------------------------------------------------------------------------

async def main() -> None:
    print("=" * 55)
    print("  SETUP VERIFY â€” TradingAgent Polymarket")
    print("=" * 55)

    env_ok    = check_env()
    clob_ok   = await check_public_clob()
    auth_ok   = await check_auth()
    balance_ok = await check_balance()

    print(f"\n{'=' * 55}")
    print("  RESUMEN")
    print(f"{'=' * 55}")
    print(f"  Env vars:         {'âœ“' if env_ok else 'âœ—'}")
    print(f"  CLOB pÃºblico:     {'âœ“' if clob_ok else 'âœ—'}")
    print(f"  Auth keys:        {'âœ“' if auth_ok else 'âœ—'}")
    print(f"  Balance USDC:     {'âœ“' if balance_ok else 'âš '}")

    if not env_ok:
        print("\n  â†’ Agrega las keys faltantes a tu .env y vuelve a correr.")

    if auth_ok and not balance_ok:
        print("\n  â†’ Para fondear tu wallet en Polygon:")
        print("     1. Compra USDC en un exchange que soporte retiro a Polygon")
        print("        (Coinbase, Binance, Kraken â€” busca 'withdraw to Polygon')")
        print("     2. O bridgea desde Ethereum: https://wallet.polygon.technology")
        print("     3. Deposita desde la UI de Polymarket â€” esto tambiÃ©n activa")
        print("        el Approve allowance automÃ¡ticamente.")

    all_ok = env_ok and clob_ok and auth_ok and balance_ok
    print(f"\n  {'âœ“ Listo para producciÃ³n' if all_ok else 'âš   Completa los pasos pendientes antes de operar'}")
    print(f"{'=' * 55}\n")


if __name__ == "__main__":
    asyncio.run(main())
