"""Muestra cuántos candidatos pasan con y sin la whitelist de tags.

Escanea una página del CLOB y aplica los filtros duros normales,
luego compara el resultado con y sin _is_unanalyzable.

Uso:
    python scripts/_diagnose_whitelist_impact.py
"""
import sys, os, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.clob_scanner import fetch_clob_markets
from phase0.filters import is_tradeable, _is_unanalyzable
from phase0.scoring import score_volatility, score_theta
from config.constants import SCANNER_MAX_SPREAD, SCANNER_MIN_DAYS, SCANNER_MAX_DAYS
from datetime import datetime, UTC


def _days(entry) -> float | None:
    if not entry.resolution_date:
        return None
    delta = entry.resolution_date - datetime.now(UTC)
    return max(0.0, delta.total_seconds() / 86400)


async def main():
    print("Fetching 4 páginas CLOB...")
    all_entries = []
    cursor = "MA=="
    for page in range(1, 5):
        print(f"  Página {page} (cursor={cursor})...")
        entries, cursor = await fetch_clob_markets(cursor)
        all_entries.extend(entries)
        if cursor == "LTE=":
            break
    entries = all_entries
    print(f"Entries totales: {len(entries)}\n")

    passed_hard = []
    spread_rejected = days_rejected = 0
    for e in entries:
        if not e.token_id_yes or not e.question:
            continue
        days = _days(e)
        if days is None:
            continue
        if e.spread > SCANNER_MAX_SPREAD:
            spread_rejected += 1
            continue
        if not (SCANNER_MIN_DAYS <= days <= SCANNER_MAX_DAYS):
            days_rejected += 1
            continue
        passed_hard.append(e)

    print(f"Pasan filtros duros (spread/days): {len(passed_hard)}")
    print(f"  Rechazados por spread>{SCANNER_MAX_SPREAD}: {spread_rejected}")
    print(f"  Rechazados por days fuera [{SCANNER_MIN_DAYS},{SCANNER_MAX_DAYS}]: {days_rejected}")

    # Distribución de spreads para entender el umbral real
    spreads = sorted([e.spread for e in entries if _days(e) is not None and SCANNER_MIN_DAYS <= _days(e) <= SCANNER_MAX_DAYS])
    if spreads:
        import statistics
        print(f"\nDistribución spreads (mercados con days OK):")
        print(f"  min={spreads[0]:.4f} | p10={spreads[int(len(spreads)*0.10)]:.4f} | p25={spreads[int(len(spreads)*0.25)]:.4f}")
        print(f"  p50={spreads[int(len(spreads)*0.50)]:.4f} | p75={spreads[int(len(spreads)*0.75)]:.4f} | max={spreads[-1]:.4f}")
        for threshold in [0.05, 0.10, 0.15, 0.20]:
            count = sum(1 for s in spreads if s <= threshold)
            print(f"  spread ≤ {threshold:.2f}: {count} mercados")

    # Sin whitelist — solo bracket filter
    passed_no_whitelist = []
    for e in passed_hard:
        tradeable, reason = is_tradeable(e.question, tags=[])  # tags vacío = skip unanalyzable
        if tradeable:
            passed_no_whitelist.append(e)

    # Con whitelist completa
    passed_with_whitelist = []
    blocked_by_whitelist = []
    for e in passed_hard:
        tradeable, reason = is_tradeable(e.question, e.tags or [])
        if tradeable:
            passed_with_whitelist.append(e)
        else:
            if reason and "unanalyzable" in reason:
                blocked_by_whitelist.append(e)

    print(f"Sin whitelist (solo bracket):      {len(passed_no_whitelist)}")
    print(f"Con whitelist (bracket+tags):      {len(passed_with_whitelist)}")
    print(f"Bloqueados por whitelist:          {len(blocked_by_whitelist)}")
    print()

    if blocked_by_whitelist:
        print("=== BLOQUEADOS POR WHITELIST ===")
        for e in blocked_by_whitelist:
            print(f"  tags={e.tags}")
            print(f"  {e.question[:80]}")
            print()

    if passed_with_whitelist:
        print("=== PASAN CON WHITELIST ===")
        for e in passed_with_whitelist:
            score_v = score_volatility(e.yes_price, e.volume_24h, e.liquidity, _days(e), e.spread)
            score_t = score_theta(e.yes_price, e.liquidity, _days(e), e.spread)
            sv = f"{score_v:.2f}" if score_v is not None else "N/A"
            st = f"{score_t:.2f}" if score_t is not None else "N/A"
            print(f"  [{e.yes_price:.2f}] spread={e.spread:.4f} days={_days(e):.1f} score_v={sv} score_t={st} tags={e.tags}")
            print(f"  {e.question[:80]}")
            print()


if __name__ == "__main__":
    asyncio.run(main())
