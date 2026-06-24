"""Domain Enricher — obtiene datos estructurados del oráculo correspondiente
e inyecta un bloque [SYSTEM FACT] con timestamp en el contexto de Fase 1.

Flujo por dominio:
  1. Extractor (LLM ~50-100 tokens) infiere qué entidades/series/activos pedir
  2. API externa retorna datos estructurados para esas entidades específicas
  3. Validación: descartar datos no relevantes al mercado
  4. Formatear como [SYSTEM FACT - source - timestamp] listo para inyectar

El News Analyst siempre tiene la última palabra — si encuentra un [OVERRIDE],
ese dato prevalece sobre cualquier [SYSTEM FACT] generado aquí.
"""
from __future__ import annotations

import asyncio
import logging
import statistics
from datetime import datetime, UTC

from core.models.market import Market
from phase1.domain.router import DomainType, classify_domain
from phase1.domain.extractor import (
    extract_sports_entities,
    extract_macro_entities,
    extract_crypto_entities,
)

logger = logging.getLogger(__name__)

_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


async def fetch_system_facts(market: Market) -> str:
    """Punto de entrada público — obtiene [SYSTEM FACT] según el dominio del mercado.

    Args:
        market: Mercado a enriquecer.

    Returns:
        Bloque [SYSTEM FACT] listo para inyectar, o string vacío si el dominio
        es GENERAL o el oráculo falla.
    """
    domain = classify_domain(market.tags, market.question)
    fetched_at = datetime.now(UTC).strftime(_TS_FORMAT)

    logger.info(
        "Domain enricher | domain=%s | market=%s | tags=%s",
        domain.value, market.market_id, market.tags,
    )

    try:
        if domain == DomainType.CRYPTO:
            return await _enrich_crypto(market, fetched_at)
        if domain == DomainType.SPORTS:
            return await _enrich_sports(market, fetched_at)
        if domain == DomainType.MACRO:
            return await _enrich_macro(market, fetched_at)
    except Exception as e:
        logger.warning(
            "Domain enricher failed | domain=%s | market=%s | error=%s — no facts injected",
            domain.value, market.market_id, e,
        )

    return ""


# ---------------------------------------------------------------------------
# Enriquecedores por dominio
# ---------------------------------------------------------------------------

async def _enrich_crypto(market: Market, fetched_at: str) -> str:
    """Inyecta precios y volatilidad solo de los activos relevantes al mercado."""
    from infrastructure.market.coingecko import get_macro_prices, get_market_chart
    import asyncio

    entities = await extract_crypto_entities(market.question)

    if not entities.assets:
        logger.info("Crypto enricher: no relevant assets identified | market=%s", market.market_id)
        return ""

    # Fetch paralelo de charts para cada activo relevante
    charts = await asyncio.gather(
        *[get_market_chart(asset, days=21) for asset in entities.assets],
        return_exceptions=True,
    )
    prices_map = {
        asset: chart
        for asset, chart in zip(entities.assets, charts)
        if not isinstance(chart, Exception) and chart
    }

    # Precios actuales
    macro = await get_macro_prices()

    lines = [
        f"[SYSTEM FACT - CoinGecko - {fetched_at}]",
        f"DOMAIN: CRYPTO",
        f"Relevant assets: {', '.join(entities.assets)}",
        f"Rationale: {entities.rationale}",
    ]

    for asset in entities.assets:
        prices = prices_map.get(asset)
        asset_upper = asset.split("-")[0].upper()
        price = macro.get(asset_upper, "?")
        price_str = f"${price:,.2f}" if isinstance(price, (int, float)) else str(price)

        if prices and len(prices) >= 2:
            ret = (prices[-1] - prices[0]) / prices[0]
            daily_rets = [
                (prices[i] - prices[i-1]) / prices[i-1]
                for i in range(1, len(prices))
            ]
            vol = statistics.stdev(daily_rets) if len(daily_rets) > 1 else 0.0
            lines.append(
                f"{asset_upper}: price={price_str} | 20d return={ret*100:+.1f}% | daily vol={vol*100:.1f}%/day"
            )
        else:
            lines.append(f"{asset_upper}: price={price_str} | chart data unavailable")

    lines.append("NOTE: Use as reference. News Analyst [OVERRIDE] takes precedence.")
    return "\n".join(lines)


async def _enrich_sports(market: Market, fetched_at: str) -> str:
    """Inyecta forma reciente de los equipos identificados por el extractor.

    Soporta fútbol (football-data.org) y NBA (balldontlie.io).
    Delega a _enrich_football o _enrich_nba según lo que detectó el extractor.
    """
    entities = await extract_sports_entities(market.question)

    if entities.is_football:
        if not entities.teams:
            logger.info("Sports enricher: football but no teams identified | market=%s", market.market_id)
            return ""
        return await _enrich_football(entities, market, fetched_at)

    if entities.is_nba:
        if not entities.teams:
            logger.info("Sports enricher: NBA but no teams identified | market=%s", market.market_id)
            return ""
        return await _enrich_nba(entities, market, fetched_at)

    logger.info("Sports enricher: non-supported sport | market=%s", market.market_id)
    return ""


async def _enrich_football(entities, market: Market, fetched_at: str) -> str:
    """Inyecta forma reciente para mercados de fútbol via football-data.org."""
    from infrastructure.data.football import (
        find_teams, get_team_matches, get_competition_matches,
        get_upcoming_from_matches, format_match_summary, resolve_competition_code,
    )

    competition_code = resolve_competition_code(entities.competition or "")
    logger.info(
        "Football enricher | teams=%s | competition=%s | code=%s",
        entities.teams, entities.competition, competition_code,
    )

    validated_teams = await find_teams(entities.teams, competition_code=competition_code)
    if not validated_teams:
        logger.info(
            "Football enricher: no teams found | market=%s | searched=%s",
            market.market_id, entities.teams,
        )
        return ""

    match_results = await asyncio.gather(
        *[get_team_matches(t["id"], limit=5) for t in validated_teams],
        return_exceptions=True,
    )

    lines = [
        f"[SYSTEM FACT - football-data.org - {fetched_at}]",
        "DOMAIN: SPORTS (Football)",
    ]
    if entities.competition:
        lines.append(f"Competition: {entities.competition}")
    lines.append(f"Rationale: {entities.rationale}")

    for team, matches in zip(validated_teams, match_results):
        team_name = team.get("name", "?")
        if isinstance(matches, Exception) or not matches:
            lines.append(f"\n{team_name}: no recent data available")
            continue
        recent = [format_match_summary(m) for m in matches]
        lines.append(f"\n{team_name} recent form (last {len(recent)} matches):")
        for r in recent:
            lines.append(f"  {r}")

    if competition_code:
        try:
            all_matches = await get_competition_matches(competition_code)
            upcoming = get_upcoming_from_matches(all_matches, limit=3)
            if upcoming:
                lines.append(f"\nUpcoming {entities.competition or competition_code} matches:")
                for m in upcoming:
                    lines.append(f"  {format_match_summary(m)}")
        except Exception as e:
            logger.warning("Could not fetch upcoming matches: %s", e)

    lines.append("\nNOTE: Use as reference. News Analyst [OVERRIDE] takes precedence.")
    return "\n".join(lines)


async def _enrich_nba(entities, market: Market, fetched_at: str) -> str:
    """Inyecta forma reciente para mercados NBA via balldontlie.io."""
    from infrastructure.data.balldontlie import (
        find_nba_team, get_team_recent_games, format_nba_game, get_team_record,
    )

    logger.info("NBA enricher | teams=%s", entities.teams)

    # Buscar todos los equipos en paralelo
    team_results = await asyncio.gather(
        *[find_nba_team(name) for name in entities.teams],
        return_exceptions=True,
    )

    validated_teams = [
        (name, team)
        for name, team in zip(entities.teams, team_results)
        if team and not isinstance(team, Exception)
    ]

    if not validated_teams:
        logger.info("NBA enricher: no teams found | market=%s | searched=%s", market.market_id, entities.teams)
        return ""

    # Fetch forma reciente secuencial — balldontlie free tier: 5 req/min
    games_results = []
    for _, team in validated_teams:
        try:
            games = await get_team_recent_games(team["id"])
        except Exception as e:
            games = e
        games_results.append(games)

    lines = [
        f"[SYSTEM FACT - balldontlie.io - {fetched_at}]",
        "DOMAIN: SPORTS (NBA Basketball)",
    ]
    if entities.competition:
        lines.append(f"Competition: {entities.competition}")
    lines.append(f"Rationale: {entities.rationale}")

    for (team_name, team), games in zip(validated_teams, games_results):
        full_name = team.get("full_name") or f"{team.get('city', '')} {team.get('name', '')}".strip()
        if isinstance(games, Exception) or not games:
            lines.append(f"\n{full_name}: no recent data available")
            continue
        wins, losses = get_team_record(games, team["id"])
        lines.append(f"\n{full_name} recent form (last {len(games)} games, {wins}W-{losses}L):")
        for g in games:
            lines.append(f"  {format_nba_game(g, team['id'])}")

    lines.append("\nNOTE: Use as reference. News Analyst [OVERRIDE] takes precedence.")
    return "\n".join(lines)


async def _enrich_macro(market: Market, fetched_at: str) -> str:
    """Inyecta solo las series FRED que el extractor identificó como relevantes."""
    from infrastructure.data.fred import get_series_batch, format_series_batch

    entities = await extract_macro_entities(market.question)

    if not entities.series_ids:
        logger.info(
            "Macro enricher: no relevant series identified | market=%s",
            market.market_id,
        )
        return ""

    batch = await get_series_batch(entities.series_ids)
    summary = format_series_batch(batch)

    lines = [
        f"[SYSTEM FACT - FRED API - {fetched_at}]",
        f"DOMAIN: MACRO",
        f"Relevant series: {', '.join(entities.series_ids)}",
        f"Rationale: {entities.rationale}",
        summary,
        "NOTE: FRED data may lag 1-4 weeks. News Analyst [OVERRIDE] takes precedence.",
    ]
    return "\n".join(lines)
