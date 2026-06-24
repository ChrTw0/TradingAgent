"""Limpia candidate_queue: marca como DONE los mercados pending que no tienen
ningún tag en la whitelist TRADEABLE_TAGS (no analizables por LLM).

Uso:
    python scripts/_clean_unanalyzable_queue.py [--dry-run]

Con --dry-run imprime qué se marcaría sin hacer cambios.
"""
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from phase0.queue import _connect, init_queue
from phase0.filters import _is_unanalyzable
from phase0.models import QueueStatus
from datetime import datetime, UTC
import json

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Solo mostrar, no modificar")
    args = parser.parse_args()

    init_queue()

    with _connect() as conn:
        rows = conn.execute(
            "SELECT market_id, question, tags FROM candidate_queue WHERE status = ?",
            (QueueStatus.PENDING.value,),
        ).fetchall()

    print(f"Pendientes en cola: {len(rows)}")
    print()

    to_clean = []
    for row in rows:
        try:
            tags = json.loads(row["tags"]) if row["tags"] else []
        except (ValueError, TypeError):
            tags = []

        if _is_unanalyzable(row["question"], tags):
            to_clean.append((row["market_id"], row["question"][:70], tags))

    print(f"No analizables encontrados: {len(to_clean)}")
    print()

    for market_id, question, tags in to_clean:
        print(f"  [{market_id[:12]}...] tags={tags} | {question}")

    if not to_clean:
        print("Nada que limpiar.")
        return

    if args.dry_run:
        print("\n[DRY RUN] No se hicieron cambios.")
        return

    print()
    confirm = input(f"¿Marcar {len(to_clean)} mercados como DONE? [s/N] ").strip().lower()
    if confirm != "s":
        print("Cancelado.")
        return

    now = datetime.now(UTC).isoformat()
    with _connect() as conn:
        for market_id, _, _ in to_clean:
            conn.execute(
                "UPDATE candidate_queue SET status = ?, updated_at = ? WHERE market_id = ?",
                (QueueStatus.DONE.value, now, market_id),
            )
        conn.commit()

    print(f"Marcados como DONE: {len(to_clean)}")


if __name__ == "__main__":
    main()
