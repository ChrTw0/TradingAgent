from __future__ import annotations

from urllib.parse import urlparse

# Dominios de noticias confiables (configurados en stack_tecnologico.md)
TRUSTED_DOMAINS: frozenset[str] = frozenset({
    # Noticias generales
    "reuters.com",
    "bbc.com",
    "bbc.co.uk",
    "bloomberg.com",
    "ft.com",
    "wsj.com",
    "apnews.com",
    "theguardian.com",
    "axios.com",
    "politico.com",
    "nytimes.com",
    "washingtonpost.com",
    "economist.com",
    "npr.org",
    "cnbc.com",
    "cnn.com",
    "sky.com",
    "independent.co.uk",
    "telegraph.co.uk",
    "espn.com",
    # Crypto / finanzas
    "coindesk.com",
    "theblock.co",
    "decrypt.co",
    "cointelegraph.com",
    "coingecko.com",
    "defillama.com",
    "investing.com",
    "marketwatch.com",
    "seekingalpha.com",
    # Deportes
    "uefa.com",
    "fifa.com",
    "espn.com",
    "goal.com",
    "skysports.com",
    "bbc.co.uk",
    "theathletic.com",
    "football.london",
    "marca.com",
    "as.com",
    "sport.es",
    "mundodeportivo.com",
    "nba.com",
    "nfl.com",
    "sports.yahoo.com",
    "yahoo.com",
    "msn.com",
    "cbssports.com",
    "nbcsports.com",
    "sportingnews.com",
    "90min.com",
    "givemesport.com",
    "fourfourtwo.com",
    # Política / macro
    "fivethirtyeight.com",
    "realclearpolitics.com",
    "ballotpedia.org",
    "federalreserve.gov",
    "bis.org",
})

# Dominios a descartar siempre (redes sociales, trackers, etc.)
BLOCKED_DOMAINS: frozenset[str] = frozenset({
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "youtube.com",
    "reddit.com",
    "t.co",
    "bit.ly",
    "tinyurl.com",
})


def normalize_url(url: str) -> str:
    """Elimina fragmentos y parámetros de tracking comunes."""
    parsed = urlparse(url)
    # Reconstruir sin fragmento; query se conserva (puede ser relevante)
    return parsed._replace(fragment="").geturl()


def extract_domain(url: str) -> str:
    """Devuelve el dominio base sin 'www.'"""
    host = urlparse(url).netloc.lower()
    return host.removeprefix("www.")


def is_trusted(url: str) -> bool:
    """True si el dominio está en la lista de fuentes confiables."""
    domain = extract_domain(url)
    return any(domain == d or domain.endswith(f".{d}") for d in TRUSTED_DOMAINS)


def is_blocked(url: str) -> bool:
    """True si el dominio está explícitamente bloqueado."""
    domain = extract_domain(url)
    return any(domain == d or domain.endswith(f".{d}") for d in BLOCKED_DOMAINS)


def filter_urls(urls: list[str], trusted_only: bool = False) -> list[str]:
    """Filtra una lista de URLs eliminando bloqueadas y opcionalmente
    conservando solo las de dominios confiables."""
    result = []
    for url in urls:
        if is_blocked(url):
            continue
        if trusted_only and not is_trusted(url):
            continue
        result.append(normalize_url(url))
    return result
