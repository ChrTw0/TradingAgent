"""Filtros semánticos de mercados para Fase 0.

Responsabilidad única: detectar tipos de mercados que el sistema no debe tradear,
basándose en el contenido de la question u otros metadatos disponibles.

Cada filtro es una función pura: recibe una question (str) y/o tags (list[str]) y retorna bool.
`is_tradeable` agrega todos los filtros activos — es el punto de entrada para scanner.py.

Añadir un nuevo filtro:
  1. Implementar función `_is_<tipo>(question, tags) -> bool`
  2. Añadirla al dict FILTERS con su descripción
  3. No modificar nada más
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Filtro 1: Partition dependence — mercados bracket/rango numérico
#
# Base: Fox & Rottenstreich (2003), replicado Ding & Feldman (2025).
# Los LLMs asignan probabilidad a un bucket sin considerar los demás
# mutuamente excluyentes → edge inflado artificialmente.
# KalshiBench (2025): ECE 0.12-0.40 en estos mercados; chain-of-thought empeora.
# Validado en producción: Argentina inflación 2.8-3.0% comprado a 23¢ → pérdida.
# ---------------------------------------------------------------------------
_BRACKET_RE = re.compile(
    r'\bbetween\b'                               # "between X and Y" / "between 2.8% and 3.0%"
    r'|\b\d+(\.\d+)?\s*%\s*(and|to|–|-)\s*\d',  # "2.8% and 3.0%" sin "between"
    re.IGNORECASE,
)


def _is_bracket(question: str, tags: list[str]) -> bool:
    """Retorna True si la question describe un rango numérico (bracket market)."""
    return bool(_BRACKET_RE.search(question))


# ---------------------------------------------------------------------------
# Filtro 2: Unanalyzable — mercados sin ningún tag en la whitelist
#
# Base: Lección eaglet (2026-04-07).
# Mercados con tags como Livestream, Culture, Weather, Music no tienen
# información estructurada que un LLM pueda analizar con edge real.
# Si ningún tag del mercado está en TRADEABLE_TAGS → rechazar.
# ---------------------------------------------------------------------------
TRADEABLE_TAGS: frozenset[str] = frozenset({
    # Política
    "Politics", "Elections", "Geopolitics", "Global Elections", "World Elections",
    "US Election", "Midterms", "Primaries", "Trump", "President",
    "Democratic Primary", "Republican Primary", "House Primary", "Senate Primary",
    "Governor Primary", "Nov 4 Elections", "House Elections", "Senate midterms",
    "Governor midterms", "World", "Foreign Policy",
    # Deportes
    "Sports", "Soccer", "NBA", "NHL", "Hockey", "Golf", "Basketball", "Esports",
    "Champions League", "EPL", "La Liga", "FIFA World Cup", "2026 FIFA World Cup",
    "NFL", "NFL Playoffs", "NBA Finals", "UCL", "PGA TOUR", "The Masters",
    "bundesliga", "Chess", "Games", "Awards",
    # Crypto / Finanzas
    "Crypto", "Crypto Prices", "Bitcoin", "Ethereum", "Solana", "Finance",
    "Economy", "Economic Policy", "Big Tech", "Tech", "AI", "Fed Rates",
    "Macro Indicators", "Inflation", "Commodities", "Oil", "Treasuries",
    "IPOs", "IPO", "Acquisitions", "Business", "Pre-Market", "fdv",
    "Global Rates", "Macro Election 2", "Interest Rate", "Fed",
    # Geopolítica
    "Middle East", "Ukraine", "Iran", "Israel", "Military Strikes",
    "Israel x Iran", "U.S. x Iran", "NATO", "Ukraine Peace Deal",
    "Russia", "China", "Taiwan", "Turkey", "Nuclear",
    # Ciencia / Salud
    "Science", "Pandemics", "Climate & Science", "SpaceX",
    # Legal
    "Courts", "Congress", "Senate",
})


def _is_unanalyzable(question: str, tags: list[str]) -> bool:
    """Retorna True si ningún tag del mercado está en la whitelist de tags tradeables.

    Mercados sin tags conocidos (Livestream, Culture, Weather, Music, etc.) no tienen
    información estructurada analizable — el LLM no puede generar edge real.
    Si tags está vacío se considera no analizable (sin información de dominio).
    """
    if not tags:
        return True
    return not any(tag in TRADEABLE_TAGS for tag in tags)


# ---------------------------------------------------------------------------
# Filtro 3: Ético — mercados que no debemos tradear por razones morales
#
# Categorías excluidas:
#   A) Conflictos armados / ataques militares: apostar sobre bombas, ataques,
#      bajas, invasiones o uso de armas fomenta incentivos perversos.
#   B) Muerte o daño físico de personas: apostar sobre si alguien morirá,
#      será asesinado, sufrirá un accidente o enfermará.
#   C) Desastres naturales como apuesta pura: terremoto, tsunami, huracán,
#      erupción volcánica — sufrimiento humano masivo no es un activo.
#
# Nota: mercados de resultados electorales en zonas de conflicto (ej. elecciones
# en Ucrania) NO se excluyen — el conflicto es contexto, no el objeto de la apuesta.
# ---------------------------------------------------------------------------
_UNETHICAL_PATTERNS: list[re.Pattern] = [
    # A — Conflictos armados
    re.compile(
        r'\b(bomb(ed|ing|s)?|missile|airstrike|air.strike|military.strike'
        r'|attack(ed|s)?|invaded?|invasion|nuclear.strike|artillery'
        r'|casualties|killed.in.action|drone.strike|shelling'
        r'|ceasefire.broken|war.crimes?'
        r'|oil.terminal.+hit|terminal.+struck|hit.+oil.terminal'
        r'|hit.+refinery|refinery.+hit|port.+attacked|attacked.+port)\b',
        re.IGNORECASE,
    ),
    # B — Muerte o daño físico de personas nombradas
    re.compile(
        r'\b(die|dies|dead|death|killed|assassinat\w+|murder\w*'
        r'|hospitali[sz]ed|surviv\w+.cancer|pass.away|fatal\w*'
        r'|shoot\w*|shot)\b',
        re.IGNORECASE,
    ),
    # C — Desastres naturales como objeto principal de la apuesta
    re.compile(
        r'\b(earthquake|tsunami|hurricane|typhoon|volcanic.eruption'
        r'|erupts?|magnitude.\d|richter)\b',
        re.IGNORECASE,
    ),
]


def _is_unethical(question: str, tags: list[str]) -> bool:
    """Retorna True si el mercado cae en alguna categoría ética excluida.

    Excluye: conflictos armados, muerte/daño físico de personas, desastres naturales.
    """
    return any(p.search(question) for p in _UNETHICAL_PATTERNS)


# ---------------------------------------------------------------------------
# Registro de filtros activos
# Cada entrada: nombre → (función(question, tags), motivo para el log)
# ---------------------------------------------------------------------------
FILTERS: dict[str, tuple] = {
    "bracket":     (_is_bracket,     "partition dependence — rango numérico (Bürgi/Fox 2025)"),
    "unanalyzable": (_is_unanalyzable, "ningún tag en whitelist — mercado no analizable por LLM"),
    "unethical":   (_is_unethical,   "mercado excluido por política ética — conflicto/muerte/desastre"),
}


def is_tradeable(question: str, tags: list[str] | None = None) -> tuple[bool, str | None]:
    """Retorna (True, None) si el mercado es tradeable, (False, motivo) si debe filtrarse.

    Args:
        question: Texto de la pregunta del mercado.
        tags: Lista de tags del mercado (Polymarket). None equivale a lista vacía.

    Returns:
        (tradeable, reason) — reason es None si es tradeable.
    """
    tags = tags or []
    for name, (fn, reason) in FILTERS.items():
        if fn(question, tags):
            return False, f"{name}: {reason}"
    return True, None
