"""Verifica si hay mercados duplicados (mismo evento, distintos token_ids) en el scanner.

Busca condition_ids con la misma question y muestra sus precios — si el mismo
evento aparece con precios distintos, el scanner puede estar eligiendo el incorrecto.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/_check_duplicates.py
    python scripts/_check_duplicates.py --filter "USD.AI"
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import os
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.clob_scanner import fetch_clob_markets


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--filter", default=None, help="Filtrar por substring en la pregunta")
    args = parser.parse_args()

    print("Fetching CLOB markets...")
    entries = await fetch_clob_markets()
    print(f"Total entries: {len(entries)}\n")

    # Agrupar por question normalizada
    by_question: dict[str, list] = defaultdict(list)
    for e in entries:
        key = e.question.strip().lower()
        by_question[key].append(e)

    # Filtrar si se especificó
    if args.filter:
        by_question = {
            k: v for k, v in by_question.items()
            if args.filter.lower() in k
        }

    # Mostrar duplicados (misma question, múltiples entries)
    duplicates = {k: v for k, v in by_question.items() if len(v) > 1}

    if args.filter and not duplicates:
        # Si hay filtro pero no hay duplicados, mostrar igualmente los que matchean
        singles = {k: v for k, v in by_question.items()}
        print(f"No duplicates found for '{args.filter}'. Showing all matches:\n")
        for q, entries_list in singles.items():
            for e in entries_list:
                print(f"  question : {e.question}")
                print(f"  cond_id  : {e.condition_id}")
                print(f"  token_yes: {e.token_id_yes}")
                print(f"  yes_price: {e.yes_price:.4f}")
                print(f"  spread   : {e.spread:.4f}")
                print(f"  tags     : {e.tags}")
                print()
        return

    if not duplicates:
        print("No duplicates found.")
        return

    print(f"Found {len(duplicates)} duplicate question(s):\n")
    for q, entries_list in sorted(duplicates.items()):
        print(f"QUESTION: {entries_list[0].question}")
        print(f"  {len(entries_list)} entries:")
        for e in entries_list:
            print(f"    cond_id  : {e.condition_id}")
            print(f"    token_yes: {e.token_id_yes}")
            print(f"    yes_price: {e.yes_price:.4f} | spread: {e.spread:.4f} | tags: {e.tags}")
        print()


if __name__ == "__main__":
    asyncio.run(main())
