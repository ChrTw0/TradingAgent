"""Cliente para football-data.org (free tier).

Responsabilidad única: fetch de datos estructurados de fútbol.
Free tier: 10 req/min, acceso a 13 competiciones (CL, PL, PD, SA, BL1, FL1, etc.)

Limitaciones del free tier (descubiertas via debug):
- /teams?name= NO filtra por nombre — devuelve todos los equipos paginados
- /competitions/{code}/matches NO acepta status=SCHEDULED como filtro
- La búsqueda de equipos debe hacerse via /competitions/{code}/teams y filtrar localmente

Estrategia de búsqueda:
  competition → /competitions/{code}/teams → filtro local por nombre
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, UTC
from typing import Any

import httpx

from config.settings import settings
from config.constants import FOOTBALL_DATA_BASE_URL, FOOTBALL_DATA_H2H_LIMIT
from utils.retry import async_retry

logger = logging.getLogger(__name__)

# Mapa de nombres de competición (extractor) → código API
COMPETITION_CODE_MAP: dict[str, str] = {
    "champions league": "CL",
    "uefa champions league": "CL",
    "premier league": "PL",
    "la liga": "PD",
    "primera division": "PD",
    "serie a": "SA",
    "bundesliga": "BL1",
    "ligue 1": "FL1",
    "eredivisie": "DED",
    "primeira liga": "PPL",
    "world cup": "WC",
    "fifa world cup": "WC",
    "european championship": "EC",
    "euro": "EC",
    "copa libertadores": "CLI",
}

# Cache en memoria para evitar requests repetidos dentro del mismo ciclo
_competition_teams_cache: dict[str, list[dict[str, Any]]] = {}


def _headers() -> dict[str, str]:
    key = settings.football_data_api_key
    if not key:
        raise RuntimeError(
            "FOOTBALL_DATA_API_KEY not set — register free at football-data.org"
        )
    return {"X-Auth-Token": key}


def resolve_competition_code(competition_name: str) -> str | None:
    """Convierte nombre de competición a código API.

    Args:
        competition_name: Nombre como lo devuelve el extractor LLM.

    Returns:
        Código API (ej. 'CL') o None si no se reconoce.
    """
    if not competition_name:
        return None
    key = competition_name.lower().strip()
    return COMPETITION_CODE_MAP.get(key)


@async_retry(max_attempts=3, delay_seconds=2.0)
async def get_competition_teams(competition_code: str) -> list[dict[str, Any]]:
    """Retorna todos los equipos de una competición.

    Usa caché en memoria para evitar requests repetidos.
    """
    if competition_code in _competition_teams_cache:
        return _competition_teams_cache[competition_code]

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{FOOTBALL_DATA_BASE_URL}/competitions/{competition_code}/teams",
            headers=_headers(),
        )
        resp.raise_for_status()
        data = resp.json()

    teams = data.get("teams", [])
    _competition_teams_cache[competition_code] = teams
    logger.info("Competition teams fetched | code=%s | count=%d", competition_code, len(teams))
    return teams


def find_team_in_list(name: str, teams: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Busca un equipo por nombre dentro de una lista local.

    Prioriza coincidencia exacta, luego parcial por tokens.
    """
    name_lower = name.lower().strip()

    # 1. Coincidencia exacta (insensible a mayúsculas)
    for t in teams:
        if t.get("name", "").lower() == name_lower:
            return t
        if t.get("shortName", "").lower() == name_lower:
            return t

    # 2. Coincidencia por tokens (ignora prefijos FC/CF/etc.)
    for t in teams:
        if _name_matches(name, t.get("name", "")) or _name_matches(name, t.get("shortName", "")):
            return t

    return None


async def find_teams(names: list[str], competition_code: str | None = None) -> list[dict[str, Any]]:
    """Busca múltiples equipos por nombre dentro de una competición.

    Estrategia:
    1. Si hay competition_code: busca dentro de /competitions/{code}/teams (local, sin requests extra)
    2. Fallback: intenta competiciones principales en orden hasta encontrarlos

    Args:
        names:            Lista de nombres de equipos a buscar.
        competition_code: Código de competición (ej. 'CL'). Si es None, intenta inferir.

    Returns:
        Lista de teams encontrados y validados.
    """
    # TODO: mejorar detección de selecciones nacionales para evitar buscar en ligas de clubes
    # "Peru national football team" no está en CL/PL/PD/etc. — genera ~4min de retries inútiles
    # Por ahora mantener fallback completo hasta definir estrategia correcta
    fallback_competitions = ["CL", "PL", "PD", "SA", "BL1", "FL1", "WC"]
    competitions_to_try = [competition_code] if competition_code else fallback_competitions

    found: dict[str, dict[str, Any]] = {}  # name → team

    for code in competitions_to_try:
        if len(found) == len(names):
            break  # todos encontrados
        try:
            all_teams = await get_competition_teams(code)
        except Exception as e:
            logger.warning("Could not fetch teams for competition %s: %s", code, e)
            continue

        for name in names:
            if name in found:
                continue
            team = find_team_in_list(name, all_teams)
            if team:
                logger.info("Team found | searched='%s' | found='%s' | competition=%s", name, team.get("name"), code)
                found[name] = team

    # Log equipos no encontrados
    for name in names:
        if name not in found:
            logger.warning("Team not found in any competition | searched='%s'", name)

    return list(found.values())


@async_retry(max_attempts=3, delay_seconds=2.0)
async def get_team_matches(team_id: int, limit: int = 5) -> list[dict[str, Any]]:
    """Retorna los últimos N partidos finalizados de un equipo."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{FOOTBALL_DATA_BASE_URL}/teams/{team_id}/matches",
            params={"status": "FINISHED", "limit": limit},
            headers=_headers(),
        )
        resp.raise_for_status()
        data = resp.json()

    return data.get("matches", [])


@async_retry(max_attempts=3, delay_seconds=2.0)
async def get_competition_matches(competition_code: str) -> list[dict[str, Any]]:
    """Retorna todos los partidos de una competición (sin filtro de status).

    Free tier no acepta status=SCHEDULED como parámetro.
    Filtrado por fecha/estado debe hacerse localmente.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{FOOTBALL_DATA_BASE_URL}/competitions/{competition_code}/matches",
            headers=_headers(),
        )
        resp.raise_for_status()
        data = resp.json()

    return data.get("matches", [])


def get_upcoming_from_matches(matches: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    """Filtra partidos futuros de una lista de partidos.

    El free tier no permite filtrar por status en el request,
    así que filtramos localmente por status SCHEDULED/TIMED.
    """
    upcoming_statuses = {"SCHEDULED", "TIMED", "POSTPONED"}
    now = datetime.now(UTC)
    upcoming = []
    for m in matches:
        if m.get("status") in upcoming_statuses:
            try:
                match_date = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
                if match_date >= now:
                    upcoming.append(m)
            except (KeyError, ValueError):
                pass
    upcoming.sort(key=lambda m: m.get("utcDate", ""))
    return upcoming[:limit]


def _name_matches(searched: str, found: str, threshold: float = 0.4) -> bool:
    """Verifica que el nombre encontrado sea razonablemente similar al buscado."""
    if not searched or not found:
        return False
    # Coincidencia de subcadena directa
    if searched.lower() in found.lower() or found.lower() in searched.lower():
        return True
    # Coincidencia por tokens
    stopwords = {"fc", "cf", "sc", "ac", "rc", "de", "the", "af", "1."}
    s_tokens = set(searched.lower().split()) - stopwords
    f_tokens = set(found.lower().split()) - stopwords
    if not s_tokens or not f_tokens:
        return False
    overlap = len(s_tokens & f_tokens)
    union = len(s_tokens | f_tokens)
    return (overlap / union) >= threshold


def format_match_summary(match: dict[str, Any]) -> str:
    """Formatea un partido como string legible para inyección en prompt."""
    home = match.get("homeTeam", {}).get("name", "?")
    away = match.get("awayTeam", {}).get("name", "?")
    score = match.get("score", {})
    full = score.get("fullTime", {})
    home_goals = full.get("home", "?")
    away_goals = full.get("away", "?")
    date = match.get("utcDate", "?")[:10]
    status = match.get("status", "")
    if status in ("SCHEDULED", "TIMED"):
        return f"{date}: {home} vs {away} [upcoming]"
    return f"{date}: {home} {home_goals}-{away_goals} {away}"


def format_h2h_summary(h2h_data: dict[str, Any]) -> str:
    """Formatea estadísticas H2H como string para inyección en prompt."""
    agg = h2h_data.get("aggregates", {})
    home_wins = agg.get("homeTeam", {}).get("wins", "?")
    away_wins = agg.get("awayTeam", {}).get("wins", "?")
    home_name = agg.get("homeTeam", {}).get("name", "Home")
    away_name = agg.get("awayTeam", {}).get("name", "Away")
    matches = h2h_data.get("matches", [])
    recent = [format_match_summary(m) for m in matches[:FOOTBALL_DATA_H2H_LIMIT]]
    recent_str = "\n  ".join(recent) if recent else "No recent matches"
    return (
        f"H2H last {len(matches)} matches: {home_name} wins={home_wins}, "
        f"{away_name} wins={away_wins}\nRecent:\n  {recent_str}"
    )
