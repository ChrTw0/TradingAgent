import asyncio, sys
sys.path.insert(0, '.')
from py_clob_client_v2.client import ClobClient
from config.settings import settings

async def main():
    client = ClobClient(
        host=settings.polymarket_clob_url or "https://clob.polymarket.com",
        chain_id=137,
    )
    # Buscar mercado por condition_id
    market = client.get_market('115560595042')
    print("Market:", market.get('question', '?'))
    tokens = market.get('tokens', [])
    for t in tokens:
        print(f"  outcome={t.get('outcome')} token_id={t.get('token_id')} price={t.get('price')}")

asyncio.run(main())
