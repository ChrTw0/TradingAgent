import asyncio, sys
sys.path.insert(0, '.')
from infrastructure.llm.client import chat_fast

async def main():
    response = await chat_fast([
        {"role": "user", "content": "Responde solo: OK"}
    ])
    print(f"Respuesta: {response}")

asyncio.run(main())
