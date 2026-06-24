import asyncio, sys
sys.path.insert(0, '.')
from infrastructure.market.polymarket import get_balance

async def main():
    b = await get_balance()
    print(f"Saldo disponible: {b:.4f} USDC")

asyncio.run(main())
