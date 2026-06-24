"""Escanea ~4000 mercados del CLOB (4 paginas x ~1000) y muestra todos los tags
unicos encontrados, ordenados por frecuencia. Sin repeticiones.

Uso:
    python scripts/_scan_all_tags.py
"""
import sys, os, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.clob_scanner import fetch_clob_markets
from collections import Counter

MAX_PAGES = 4

async def main():
    tag_counter: Counter = Counter()
    tag_examples: dict[str, str] = {}
    total_markets = 0
    cursor = "MA=="

    for page in range(1, MAX_PAGES + 1):
        print(f"[{page}/{MAX_PAGES}] Fetching pagina cursor={cursor}...")
        entries, cursor = await fetch_clob_markets(cursor)
        total_markets += len(entries)
        print(f"  -> {len(entries)} mercados | siguiente cursor={cursor}")

        for e in entries:
            for tag in (e.tags or []):
                tag_counter[tag] += 1
                if tag not in tag_examples:
                    tag_examples[tag] = e.question[:70]

        if cursor == "LTE=":
            print("  -> Fin del catalogo")
            break

    print(f"\nTotal mercados escaneados: {total_markets}")
    print(f"Total tags unicos: {len(tag_counter)}\n")
    print("=" * 80)
    print(f"{'COUNT':>6}  {'TAG':<45} EJEMPLO")
    print("=" * 80)
    for tag, count in tag_counter.most_common():
        example = tag_examples.get(tag, "")
        print(f"{count:>6}  {tag!r:<45} {example}")

if __name__ == "__main__":
    asyncio.run(main())
