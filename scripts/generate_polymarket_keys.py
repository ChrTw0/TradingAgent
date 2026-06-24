"""
Genera las CLOB API keys de Polymarket a partir de la private key de tu wallet.

Uso:
    cd proyecto
    python scripts/generate_polymarket_keys.py

Las keys se derivan criptogrÃ¡ficamente de tu private key (no se envÃ­an a ningÃºn servidor).
Copia los valores generados a tu .env.
"""
from __future__ import annotations

import sys
import os

# Asegurar que el path raÃ­z del proyecto estÃ© en sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from py_clob_client_v2.client import ClobClient
from config.settings import settings
from config.constants import POLYMARKET_CHAIN_ID


def main() -> None:
    private_key = settings.polymarket_private_key
    if not private_key:
        raise RuntimeError(
            "POLYMARKET_PRIVATE_KEY no configurada. "
            "Agrega tu private key de Polygon al .env antes de ejecutar este script."
        )

    clob_url = settings.polymarket_clob_url or "https://clob.polymarket.com"

    print(f"Conectando a {clob_url} (chain_id={POLYMARKET_CHAIN_ID})...")

    client = ClobClient(
        host=clob_url,
        chain_id=POLYMARKET_CHAIN_ID,
        key=private_key,
    )

    print("Derivando CLOB API keys...")
    creds = client.create_or_derive_api_creds()

    print("\nâœ“ Keys generadas. Agrega estos valores a tu .env:\n")
    print(f"POLYMARKET_API_KEY={creds.api_key}")
    print(f"POLYMARKET_API_SECRET={creds.api_secret}")
    print(f"POLYMARKET_API_PASSPHRASE={creds.api_passphrase}")
    print("\nâš  Guarda estos valores. No los compartas ni subas a git.")


if __name__ == "__main__":
    main()
