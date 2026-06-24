"""Test de FRED API + extractor de entidades macroeconómicas.

Ejecutar: python scripts/test_fred_api.py
Requiere: FRED_API_KEY en .env + LLM configurado
Registro gratuito: https://fred.stlouisfed.org/docs/api/api_key.html

Qué mapea este test:
  1. Extracción de series FRED relevantes via LLM (por pregunta de mercado)
  2. Fetch de las series identificadas
  3. Formato de salida por serie
  4. Bloque [SYSTEM FACT] completo que se inyectaría al pipeline
  5. Qué series están disponibles en FRED (exploración)
"""
import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from phase1.domain.extractor import extract_macro_entities
from phase1.domain.enricher import fetch_system_facts
from infrastructure.data.fred import get_series, get_series_batch, format_series_summary, format_series_batch
from core.models.market import Market
from datetime import datetime, UTC, timedelta


TEST_QUESTIONS = [
    "Will the Federal Reserve cut interest rates in June 2026?",
    "Will US inflation drop below 2% by Q3 2026?",
    "Will the US unemployment rate exceed 5% in 2026?",
    "Will the US enter a recession in 2026?",
    "Will the 10-year Treasury yield exceed 5% in 2026?",
]

# Series disponibles para explorar
ALL_SERIES = {
    "CPIAUCSL": "CPI All Urban Consumers",
    "FEDFUNDS": "Federal Funds Rate",
    "UNRATE": "Unemployment Rate",
    "GDP": "Real GDP",
    "T10YIE": "10Y Breakeven Inflation",
    "DGS10": "10Y Treasury Yield",
    "VIXCLS": "VIX Volatility Index",
}


async def main():
    print("=" * 60)
    print("TEST: FRED API + Macro Entity Extractor")
    print("=" * 60)
    total_start = time.perf_counter()

    # --- 1. Extracción de series relevantes por pregunta ---
    print("\n[1] Entity extraction via LLM — which FRED series per question?")
    for q in TEST_QUESTIONS:
        t0 = time.perf_counter()
        entities = await extract_macro_entities(q)
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"\n  Q: {q[:65]}")
        print(f"     series={entities.series_ids}")
        print(f"     rationale: {entities.rationale}")
        print(f"     latency: {elapsed:.0f}ms")

    # --- 2. Fetch de todas las series disponibles ---
    print("\n\n[2] Fetch all available FRED series (exploration)")
    for series_id, label in ALL_SERIES.items():
        try:
            t0 = time.perf_counter()
            obs = await get_series(series_id, limit=3)
            elapsed = (time.perf_counter() - t0) * 1000
            summary = format_series_summary(obs, label)
            print(f"  {series_id}: {summary} | latency: {elapsed:.0f}ms")
        except Exception as e:
            print(f"  {series_id}: ERROR — {e}")

    # --- 3. Batch fetch quirúrgico (solo series relevantes) ---
    print("\n[3] Surgical batch fetch for 'Will Fed cut rates?'")
    entities = await extract_macro_entities(TEST_QUESTIONS[0])
    print(f"  Series identified: {entities.series_ids}")
    t0 = time.perf_counter()
    batch = await get_series_batch(entities.series_ids)
    elapsed = (time.perf_counter() - t0) * 1000
    print(format_series_batch(batch))
    print(f"  Batch fetch latency: {elapsed:.0f}ms ({len(entities.series_ids)} series parallel)")

    # --- 4. Bloque [SYSTEM FACT] completo por mercado ---
    print("\n[4] Full [SYSTEM FACT] blocks for each test market")
    for i, q in enumerate(TEST_QUESTIONS[:3]):
        market = Market(
            market_id=f"test-macro-{i:03d}",
            question=q,
            category="Economics",
            resolution_date=datetime.now(UTC) + timedelta(days=90),
            current_price_yes=0.45,
            volume_24h_usdc=8000,
            volume_7d_usdc=45000,
            tags=["Economics", "Macro"],
        )
        t0 = time.perf_counter()
        facts = await fetch_system_facts(market)
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"\n  Market: {q[:60]}")
        print(facts if facts else "  No facts generated")
        print(f"  fetch_system_facts latency: {elapsed:.0f}ms (extractor + API calls)")

    total = (time.perf_counter() - total_start) * 1000
    print(f"\n  Total test latency: {total:.0f}ms")
    print("=" * 60)
    print("TEST COMPLETE")


if __name__ == "__main__":
    asyncio.run(main())
