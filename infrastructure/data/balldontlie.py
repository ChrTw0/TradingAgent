"""Cliente para BallDontLie API v1 (NBA).

Responsabilidad única: fetch de datos estructurados de la NBA.
Free tier: requiere API key, rate limit 5 req/min.

Endpoints usados:
- GET /teams                              → todos los equipos (filtro local)
- GET /games?team_ids[]=<id>&seasons[]=<year>  → partidos de la temporada

Estrategia de búsqueda de equipos:
  Trae todos los equipos una sola vez (30 equipos NBA) → cache global →
  filtro local por nombre. Evita el endpoint /teams?search= que no existe.

Nota sobre rate limit (5 req/min free tier):
  find_nba_team usa el cache global — solo 1 request para todos los equipos.
  get_team_recent_games hace 1 request por equipo — para 2 equipos = 2 req.
  Total por ciclo: ~3 requests, dentro del límite.
"""
from __future__ import annotations

import logging
from datetime import datetime, UTC
from typing import Any

import asyncio
import httpx

from config.constants import BALLDONTLIE_BASE_URL, NBA_RECENT_GAMES_LIMIT
from config.settings import settings
from utils.retry import async_retry

logger = logging.getLogger(__name__)

# Alias de ciudades abreviadas → nombre completo.
# La API usa nombres cortos ("LA Clippers") pero el LLM extractor devuelve
# nombres largos ("Los Angeles Clippers"). Necesario para matching local.
NBA_CITY_ALIASES: dict[str, str] = {
    "la": "los angeles",
    "ny": "new york",
    "new york city": "new york",
    "nyc": "new york",
    "gs": "golden state",
    "okc": "oklahoma city",
    "sa": "san antonio",
    "nola": "new orleans",
    "pdx": "portland",
    "phx": "phoenix",
    "indy": "indiana",
    "nawlins": "new orleans",
}

# Cache global de todos los equipos NBA — se carga una sola vez por proceso
_all_teams_cache: list[dict[str, Any]] = []
_teams_cache_lock = asyncio.Lock()


def _headers() -> dict[str, str]:
    """Retorna headers de autenticación. Lanza RuntimeError si falta la key."""
    key = settings.balldontlie_api_key
    if not key:
        raise RuntimeError(
            "BALLDONTLIE_API_KEY no configurada. "
            "Regístrate en https://www.balldontlie.io y añádela al .env"
        )
    return {"Authorization": key}


def _current_nba_season() -> int:
    """Retorna el año de inicio de la temporada NBA activa.

    La temporada NBA empieza en octubre. Si estamos en oct-dic,
    la temporada activa es el año actual. Si estamos en ene-sep,
    la temporada activa empezó el año anterior.

    Ejemplo: marzo 2026 → temporada 2025 (2025-26 season).
    """
    now = datetime.now(UTC)
    return now.year if now.month >= 10 else now.year - 1


def _normalize(name: str) -> str:
    """Normaliza un nombre para comparación (lowercase, sin puntuación)."""
    return name.lower().replace(".", "").replace("-", " ").strip()


def _expand_city(name: str) -> str:
    """Expande abreviaturas de ciudad usando NBA_CITY_ALIASES.

    Ejemplo: "la clippers" → "los angeles clippers"
    """
    for abbr, full_city in NBA_CITY_ALIASES.items():
        if name == abbr or name.startswith(abbr + " "):
            return full_city + name[len(abbr):]
    return name


def _team_matches(query: str, team: dict[str, Any]) -> bool:
    """Verifica si un equipo corresponde al nombre buscado.

    Maneja abreviaturas de ciudad (API usa "LA Clippers", LLM devuelve
    "Los Angeles Clippers") expandiendo ambos lados antes de comparar.
    """
    q = _expand_city(_normalize(query))
    full = _expand_city(_normalize(
        team.get("full_name", "") or f"{team.get('city', '')} {team.get('name', '')}"
    ))
    abbrev = (team.get("abbreviation") or "").lower()
    name_only = _normalize(team.get("name", ""))

    # Match exacto o por abreviatura
    if q == full or _normalize(query) == abbrev:
        return True
    # Token subset — todos los tokens de la query en el nombre completo expandido
    q_tokens = set(q.split())
    if q_tokens and q_tokens.issubset(set(full.split())):
        return True
    # Nombre del equipo (sin ciudad) contenido en la query expandida
    if name_only and name_only in q:
        return True
    return False


@async_retry(max_attempts=3, delay_seconds=2.0)
async def _fetch_all_teams() -> list[dict[str, Any]]:
    """Trae todos los equipos NBA (30 equipos, una sola request)."""
    async with httpx.AsyncClient(timeout=10.0, headers=_headers()) as client:
        resp = await client.get(
            f"{BALLDONTLIE_BASE_URL}/teams",
            params={"per_page": 100},
        )
        resp.raise_for_status()
    return resp.json().get("data", [])


async def find_nba_team(name: str) -> dict[str, Any] | None:
    """Busca un equipo NBA por nombre. Retorna el dict del equipo o None.

    Usa cache global de equipos — solo hace 1 request HTTP la primera vez.
    Lock asyncio garantiza que llamadas paralelas no disparen múltiples fetches.
    """
    global _all_teams_cache
    if not _all_teams_cache:
        async with _teams_cache_lock:
            # Double-check dentro del lock — otra coroutine pudo haberlo cargado
            if not _all_teams_cache:
                _all_teams_cache = await _fetch_all_teams()
                logger.info("NBA teams cache loaded: %d teams", len(_all_teams_cache))

    matched = [t for t in _all_teams_cache if _team_matches(name, t)]

    if not matched:
        logger.info("NBA team not found | query=%s", name)
        return None

    result = matched[0]
    logger.info("NBA team found | query=%s → %s (id=%s)", name, result.get("full_name"), result.get("id"))
    return result


@async_retry(max_attempts=3, delay_seconds=2.0)
async def get_team_recent_games(team_id: int, limit: int = NBA_RECENT_GAMES_LIMIT) -> list[dict[str, Any]]:
    """Retorna los últimos N partidos jugados por el equipo en la temporada activa."""
    season = _current_nba_season()

    async with httpx.AsyncClient(timeout=10.0, headers=_headers()) as client:
        resp = await client.get(
            f"{BALLDONTLIE_BASE_URL}/games",
            params={
                "team_ids[]": team_id,
                "seasons[]": season,
                "per_page": 100,
            },
        )
        resp.raise_for_status()
        games = resp.json().get("data", [])

    # Solo partidos ya jugados (score > 0)
    played = [
        g for g in games
        if (g.get("home_team_score") or 0) + (g.get("visitor_team_score") or 0) > 0
    ]
    played.sort(key=lambda g: g.get("date", ""), reverse=True)
    return played[:limit]


def format_nba_game(game: dict[str, Any], team_id: int) -> str:
    """Formatea un partido como string legible desde perspectiva del equipo.

    Ejemplo: "2026-03-15: LA Clippers 112-98 vs New Orleans Pelicans (W)"
    """
    date_raw = (game.get("date") or "")[:10]
    home = game.get("home_team") or {}
    visitor = game.get("visitor_team") or {}
    home_score = game.get("home_team_score") or 0
    visitor_score = game.get("visitor_team_score") or 0

    is_home = home.get("id") == team_id
    if is_home:
        team_name = home.get("full_name") or f"{home.get('city', '')} {home.get('name', '')}".strip()
        opp_name = visitor.get("full_name") or f"{visitor.get('city', '')} {visitor.get('name', '')}".strip()
        team_score, opp_score = home_score, visitor_score
        venue = "vs"
    else:
        team_name = visitor.get("full_name") or f"{visitor.get('city', '')} {visitor.get('name', '')}".strip()
        opp_name = home.get("full_name") or f"{home.get('city', '')} {home.get('name', '')}".strip()
        team_score, opp_score = visitor_score, home_score
        venue = "@"

    result = "W" if team_score > opp_score else "L"
    return f"{date_raw}: {team_name} {team_score}-{opp_score} {venue} {opp_name} ({result})"


def get_team_record(games: list[dict[str, Any]], team_id: int) -> tuple[int, int]:
    """Calcula el récord W-L del equipo en los partidos dados."""
    wins = losses = 0
    for g in games:
        is_home = (g.get("home_team") or {}).get("id") == team_id
        home_score = g.get("home_team_score") or 0
        visitor_score = g.get("visitor_team_score") or 0
        team_score = home_score if is_home else visitor_score
        opp_score = visitor_score if is_home else home_score
        if team_score > opp_score:
            wins += 1
        else:
            losses += 1
    return wins, losses
