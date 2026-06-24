import asyncio, sys
sys.path.insert(0, '.')
from bot.notifications import _send

async def main():
    await _send('TradingAgent conectado. Telegram funcionando.')
    print("Mensaje enviado OK")

asyncio.run(main())
