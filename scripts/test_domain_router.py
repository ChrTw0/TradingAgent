"""Test del Domain Router + Extractor — verificar clasificación e inferencia de entidades.

Ejecutar: python scripts/test_domain_router.py
No requiere API keys para el router. El extractor requiere LLM configurado.
"""
import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from phase1.domain.router import classify_domain, DomainType
from phase1.domain.extractor import (
    extract_sports_entities,
    extract_macro_entities,
    extract_crypto_entities,
)


ROUTER_CASES = [
    # (tags, question, expected_domain)
    (["Sports", "Soccer"], "Will Barcelona beat Newcastle in the Champions League?", DomainType.SPORTS),
    (["Sports", "Basketball"], "Will the Lakers win the NBA Championship?", DomainType.SPORTS),
    (["Crypto"], "Will BTC reach $100k before April 2026?", DomainType.CRYPTO),
    ([], "Will Bitcoin hit $150,000 in 2026?", DomainType.CRYPTO),
    (["Economics", "Fed"], "Will the Fed cut rates in June 2026?", DomainType.MACRO),
    ([], "Will US inflation drop below 2% by Q3 2026?", DomainType.MACRO),
    (["Politics"], "Will Trump win the 2028 US presidential election?", DomainType.GENERAL),
    ([], "Will SpaceX launch Starship to Mars in 2026?", DomainType.GENERAL),
    (["Crypto", "Economics"], "Will Ethereum ETF see $1B inflows?", DomainType.CRYPTO),
    ([], "Will the US GDP grow more than 2% in 2026?", DomainType.MACRO),
]

EXTRACTOR_CASES = [
    # (domain, question)
    ("sports",  "Will Barcelona beat Newcastle in the Champions League second leg?"),
    ("sports",  "Will Novak Djokovic win Wimbledon 2026?"),
    ("macro",   "Will the Fed cut interest rates in June 2026?"),
    ("macro",   "Will US unemployment exceed 5% in 2026?"),
    ("macro",   "Will the 10-year Treasury yield stay above 4.5%?"),
    ("crypto",  "Will BTC reach $150,000 before December 2026?"),
    ("crypto",  "Will Ethereum flip Bitcoin in market cap?"),
]


def test_router():
    print("=" * 60)
    print("TEST 1: Domain Router — classify_domain()")
    print("=" * 60)

    passed = 0
    failed = 0
    t0 = time.perf_counter()

    for tags, question, expected in ROUTER_CASES:
        result = classify_domain(tags, question)
        ok = result == expected
        status = "✓" if ok else "✗"
        passed += ok
        failed += (not ok)
        print(f"\n  {status} [{result.value}] (expected: {expected.value})")
        print(f"     tags={tags}")
        print(f"     q={question[:70]}")

    elapsed = time.perf_counter() - t0
    print(f"\nResults: {passed}/{len(ROUTER_CASES)} passed | latency: {elapsed*1000:.1f}ms total (pure Python, no I/O)")
    return failed == 0


async def test_extractor():
    print("\n" + "=" * 60)
    print("TEST 2: Entity Extractor — LLM inference")
    print("=" * 60)

    total_start = time.perf_counter()

    for domain, question in EXTRACTOR_CASES:
        print(f"\n  [{domain.upper()}] {question[:65]}")
        t0 = time.perf_counter()
        try:
            if domain == "sports":
                e = await extract_sports_entities(question)
                elapsed = (time.perf_counter() - t0) * 1000
                print(f"     teams={e.teams} | competition={e.competition} | is_football={e.is_football}")
                print(f"     rationale: {e.rationale}")
            elif domain == "macro":
                e = await extract_macro_entities(question)
                elapsed = (time.perf_counter() - t0) * 1000
                print(f"     series={e.series_ids}")
                print(f"     rationale: {e.rationale}")
            elif domain == "crypto":
                e = await extract_crypto_entities(question)
                elapsed = (time.perf_counter() - t0) * 1000
                print(f"     assets={e.assets}")
                print(f"     rationale: {e.rationale}")
            print(f"     latency: {elapsed:.0f}ms")
        except Exception as ex:
            elapsed = (time.perf_counter() - t0) * 1000
            print(f"     ERROR: {ex} ({elapsed:.0f}ms)")

    total = (time.perf_counter() - total_start) * 1000
    print(f"\n  Total extractor latency: {total:.0f}ms ({len(EXTRACTOR_CASES)} calls sequential)")


async def main():
    router_ok = test_router()

    print("\n")
    await test_extractor()

    print("\n" + "=" * 60)
    if router_ok:
        print("Router: ✓ all classifications correct")
    else:
        print("Router: ⚠ some classifications unexpected — review constants.py")
    print("Extractor: check output above for quality of entity inference")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
