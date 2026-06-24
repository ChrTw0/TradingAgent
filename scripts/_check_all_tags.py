"""Escanea una pagina del CLOB y muestra todos los tags unicos con ejemplos.
Sirve para definir la whitelist de tags tradeables.
"""
import sys, os, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.clob_scanner import fetch_clob_markets
from collections import Counter

async def main():
    print("Fetching pagina CLOB...")
    entries, next_cursor = await fetch_clob_markets("MA==")
    print(f"Mercados obtenidos: {len(entries)}")

    tag_counter = Counter()
    tag_examples: dict[str, list[str]] = {}

    for e in entries:
        for tag in (e.tags or []):
            tag_counter[tag] += 1
            if tag not in tag_examples:
                tag_examples[tag] = []
            if len(tag_examples[tag]) < 2:
                tag_examples[tag].append(e.question[:60])

    print(f"\nTotal tags unicos: {len(tag_counter)}")
    print("\n=== TAGS ordenados por frecuencia ===")
    for tag, count in tag_counter.most_common():
        examples = " | ".join(tag_examples[tag])
        print(f"  [{count:4d}] {tag!r:40s} ex: {examples[:80]}")

asyncio.run(main())
