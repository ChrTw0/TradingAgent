"""Diagnóstico: compara get_order_book vs get_clob_price para el token NO del trade ABORTED."""
import asyncio
import sqlite3
import sys
sys.path.insert(0, '.')

from infrastructure.market.polymarket import get_order_book, get_clob_price


async def main():
    conn = sqlite3.connect('data/tradingagent.db')
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT trade_id, market_id, action, entry_price FROM trades WHERE trade_id LIKE 'b6c4ed43fe%'")
    row = cur.fetchone()
    conn.close()

    if not row:
        print("Trade b6c4ed43fe no encontrado en DB")
        return

    token_id = row['market_id']
    action = row['action']
    price = row['entry_price']
    print(f"trade_id : {row['trade_id'][:12]}...")
    print(f"action   : {action}")
    print(f"price    : {price}")
    print(f"token_id : {token_id[:20]}...")
    print()

    book1 = await get_order_book(token_id)
    print(f"get_order_book  → best_bid={book1.best_bid:.4f}  best_ask={book1.best_ask:.4f}  ask_depth={book1.ask_depth_usdc:.2f}")

    book2 = await get_clob_price(token_id)
    print(f"get_clob_price  → best_bid={book2.best_bid:.4f}  best_ask={book2.best_ask:.4f}")

    print()
    cond1 = book1.ask_depth_usdc == 0 or book1.best_ask > price + 0.01
    cond2 = book2.best_ask > price + 0.01
    print(f"Bloqueo con get_order_book : {cond1}  (ask_depth={book1.ask_depth_usdc:.2f}, best_ask={book1.best_ask:.4f} vs limit={price+0.01:.4f})")
    print(f"Bloqueo con get_clob_price : {cond2}  (best_ask={book2.best_ask:.4f} vs limit={price+0.01:.4f})")


asyncio.run(main())
