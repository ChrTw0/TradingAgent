"""Test de football-data.org + extractor de entidades deportivas.

Ejecutar: python scripts/test_football_api.py
Requiere: FOOTBALL_DATA_API_KEY en .env + LLM configurado
Registro gratuito: https://www.football-data.org/client/register

Qué mapea este test:
  1. Extracción de entidades (equipos, competición) via LLM
  2. Búsqueda y validación de equipos en la API
  3. Forma reciente de cada equipo encontrado
  4. Próximos partidos por competición
  5. Bloque [SYSTEM FACT] completo que se inyectaría al pipeline
"""
import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from phase1.domain.extractor import extract_sports_entities
from phase1.domain.enricher import fetch_system_facts
from infrastructure.data.football import (
    find_teams,
    get_team_matches,
    get_competition_matches,
    get_upcoming_from_matches,
    format_match_summary,
    resolve_competition_code,
)
from core.models.market import Market
from datetime import datetime, UTC, timedelta


TEST_QUESTIONS = [
    "Will Barcelona beat Newcastle in the Champions League second leg?",
    "Will Real Madrid win La Liga this season?",
    "Will Manchester City win the Premier League?",
    "Will Argentina win the 2026 World Cup?",
    "Will Novak Djokovic win Wimbledon 2026?",   # non-football → is_football=False
]


async def main():
    print("=" * 60)
    print("TEST: football-data.org + Entity Extractor")
    print("=" * 60)
    total_start = time.perf_counter()

    # --- 1. Extracción de entidades para cada pregunta ---
    print("\n[1] Entity extraction via LLM")
    for q in TEST_QUESTIONS:
        t0 = time.perf_counter()
        entities = await extract_sports_entities(q)
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"\n  Q: {q[:65]}")
        print(f"     teams={entities.teams} | competition={entities.competition} | is_football={entities.is_football}")
        print(f"     rationale: {entities.rationale}")
        print(f"     latency: {elapsed:.0f}ms")

    # --- 2. Búsqueda + validación de equipos ---
    print("\n\n[2] Team search + validation (football-data.org)")
    football_q = TEST_QUESTIONS[0]  # Barcelona vs Newcastle
    entities = await extract_sports_entities(football_q)

    if entities.is_football and entities.teams:
        competition_code = resolve_competition_code(entities.competition or "")
        print(f"  Searching for: {entities.teams} | competition_code={competition_code}")
        t0 = time.perf_counter()
        validated = await find_teams(entities.teams, competition_code=competition_code)
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"  Validated teams: {[t.get('name') for t in validated]} | latency: {elapsed:.0f}ms")

        # --- 3. Forma reciente de cada equipo ---
        print("\n[3] Recent form for validated teams")
        for team in validated:
            t0 = time.perf_counter()
            matches = await get_team_matches(team["id"], limit=5)
            elapsed = (time.perf_counter() - t0) * 1000
            print(f"\n  {team['name']} (latency: {elapsed:.0f}ms):")
            for m in matches:
                print(f"    {format_match_summary(m)}")
    else:
        print("  No football teams identified — skipping")

    # --- 4. Próximos partidos Champions League ---
    print("\n[4] Upcoming Champions League matches (filtered locally)")
    try:
        t0 = time.perf_counter()
        all_matches = await get_competition_matches("CL")
        upcoming = get_upcoming_from_matches(all_matches, limit=5)
        elapsed = (time.perf_counter() - t0) * 1000
        if upcoming:
            for m in upcoming:
                print(f"  {format_match_summary(m)}")
        else:
            print(f"  No upcoming CL matches found (total matches fetched: {len(all_matches)})")
        print(f"  latency: {elapsed:.0f}ms")
    except Exception as e:
        print(f"  Error: {e}")

    # --- 5. Bloque [SYSTEM FACT] completo ---
    print("\n[5] Full [SYSTEM FACT] block for pipeline")
    market = Market(
        market_id="test-football-001",
        question=TEST_QUESTIONS[0],
        category="Sports",
        resolution_date=datetime.now(UTC) + timedelta(days=2),
        current_price_yes=0.62,
        volume_24h_usdc=15000,
        volume_7d_usdc=80000,
        tags=["Sports", "Soccer", "Champions League"],
    )
    t0 = time.perf_counter()
    facts = await fetch_system_facts(market)
    elapsed = (time.perf_counter() - t0) * 1000
    print(facts if facts else "  No facts generated")
    print(f"\n  fetch_system_facts latency: {elapsed:.0f}ms (extractor + API calls)")

    total = (time.perf_counter() - total_start) * 1000
    print(f"\n  Total test latency: {total:.0f}ms")
    print("\n" + "=" * 60)
    print("TEST COMPLETE")


if __name__ == "__main__":
    asyncio.run(main())
