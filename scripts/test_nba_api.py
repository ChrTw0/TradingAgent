"""Test de balldontlie.io + extractor NBA.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/test_nba_api.py
"""
from __future__ import annotations

import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from phase1.domain.extractor import extract_sports_entities
from phase1.domain.enricher import fetch_system_facts
from infrastructure.data.balldontlie import find_nba_team, get_team_recent_games, format_nba_game, get_team_record
from core.models.market import Market
from datetime import datetime, UTC, timedelta

TEST_QUESTIONS = [
    "Will the LA Clippers beat the New Orleans Pelicans?",
    "Will LeBron James win the 2025-2026 NBA MVP?",
    "Will the Boston Celtics win the 2026 NBA Finals?",
    "Will the Golden State Warriors make the playoffs?",
    "Will FC Barcelona win the Champions League?",   # fútbol — no debe ser NBA
    "Will Bitcoin hit 100k?",                        # crypto — no debe ser NBA
]


async def main() -> None:
    print("=" * 60)
    print("TEST: balldontlie.io + NBA Entity Extractor")
    print("=" * 60)

    # --- 1. Extracción de entidades ---
    print("\n[1] Entity extraction — is_nba detection")
    for q in TEST_QUESTIONS:
        t0 = time.perf_counter()
        entities = await extract_sports_entities(q)
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"\n  Q: {q[:65]}")
        print(f"     is_football={entities.is_football} | is_nba={entities.is_nba} | teams={entities.teams}")
        print(f"     rationale: {entities.rationale}")
        print(f"     latency: {elapsed:.0f}ms")

    # --- 2. Búsqueda de equipos NBA ---
    print("\n\n[2] Team search — balldontlie.io")
    nba_names = ["LA Clippers", "New Orleans Pelicans", "Los Angeles Lakers", "Boston Celtics"]
    for name in nba_names:
        t0 = time.perf_counter()
        team = await find_nba_team(name)
        elapsed = (time.perf_counter() - t0) * 1000
        if team:
            print(f"  ✓ '{name}' → {team.get('full_name')} (id={team.get('id')}, abbr={team.get('abbreviation')}) | {elapsed:.0f}ms")
        else:
            print(f"  ✗ '{name}' → not found | {elapsed:.0f}ms")

    # --- 3. Forma reciente de equipos ---
    print("\n[3] Recent games — Clippers & Pelicans")
    clippers = await find_nba_team("LA Clippers")
    pelicans = await find_nba_team("New Orleans Pelicans")

    for name, team in [("Clippers", clippers), ("Pelicans", pelicans)]:
        if not team:
            print(f"  {name}: team not found")
            continue
        t0 = time.perf_counter()
        games = await get_team_recent_games(team["id"])
        elapsed = (time.perf_counter() - t0) * 1000
        wins, losses = get_team_record(games, team["id"])
        print(f"\n  {team.get('full_name')} ({wins}W-{losses}L last {len(games)} games) | {elapsed:.0f}ms:")
        for g in games:
            print(f"    {format_nba_game(g, team['id'])}")

    # --- 4. SYSTEM FACT completo ---
    print("\n[4] Full [SYSTEM FACT] block for pipeline")
    market = Market(
        market_id="test-nba-001",
        question="Will the LA Clippers beat the New Orleans Pelicans?",
        category="Sports",
        resolution_date=datetime.now(UTC) + timedelta(hours=8),
        current_price_yes=0.55,
        volume_24h_usdc=50000,
        volume_7d_usdc=300000,
        tags=["Sports", "NBA", "Basketball"],
    )
    t0 = time.perf_counter()
    facts = await fetch_system_facts(market)
    elapsed = (time.perf_counter() - t0) * 1000
    print(facts if facts else "  No facts generated")
    print(f"\n  fetch_system_facts latency: {elapsed:.0f}ms")

    print("\n" + "=" * 60)
    print("TEST COMPLETE")


if __name__ == "__main__":
    asyncio.run(main())
