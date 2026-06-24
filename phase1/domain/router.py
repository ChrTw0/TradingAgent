"""Domain Router — clasifica un mercado en su dominio para enrutarlo al oráculo correcto.

Responsabilidad única: clasificación de dominio. Sin I/O, sin side effects.
Usa tags de Polymarket primero (determinista), keywords como fallback.
"""
from __future__ import annotations

from enum import Enum

from config.constants import (
    DOMAIN_SPORTS_TAGS,
    DOMAIN_MACRO_TAGS,
    DOMAIN_POLITICS_TAGS,
    DOMAIN_SPORTS_KEYWORDS,
    DOMAIN_MACRO_KEYWORDS,
    DOMAIN_POLITICS_KEYWORDS,
    REGIME_CRYPTO_KEYWORDS,
)


class DomainType(str, Enum):
    CRYPTO = "CRYPTO"
    SPORTS = "SPORTS"
    MACRO = "MACRO"
    POLITICS = "POLITICS"
    GENERAL = "GENERAL"   # fallback — SearXNG es el oráculo


def classify_domain(tags: list[str], question: str) -> DomainType:
    """Clasifica el dominio de un mercado.

    Prioridad:
    1. Tags exactos de Polymarket (más confiable — determinista)
    2. Keywords en la pregunta del mercado (fallback)

    Orden de prioridad por tag: Sports > Crypto > Politics > Macro
    Sports y Crypto son muy específicos; Politics antes que Macro porque
    "Macro Geopolitics" y "Macro Election" son tags políticos reales de Polymarket.

    Args:
        tags:     Tags del mercado según Polymarket API.
        question: Pregunta del mercado en texto.

    Returns:
        DomainType correspondiente.
    """
    tags_normalized = {t.lower() for t in tags}
    question_lower = question.lower()

    # --- 1. Tag-based classification (determinista) ---
    if any(t.lower() in tags_normalized for t in DOMAIN_SPORTS_TAGS):
        return DomainType.SPORTS

    if any(kw in question_lower for kw in REGIME_CRYPTO_KEYWORDS):
        if any(t.lower() in tags_normalized for t in DOMAIN_MACRO_TAGS):
            return DomainType.CRYPTO

    if any(t.lower() in tags_normalized for t in DOMAIN_POLITICS_TAGS):
        return DomainType.POLITICS

    if any(t.lower() in tags_normalized for t in DOMAIN_MACRO_TAGS):
        return DomainType.MACRO

    # --- 2. Keyword-based fallback ---
    # Orden: crypto > sports > politics > macro
    # Crypto y sports tienen keywords muy específicos.
    # Politics antes que macro para no clasificar geopolítica como Finance.
    if any(kw in question_lower for kw in REGIME_CRYPTO_KEYWORDS):
        return DomainType.CRYPTO

    if any(kw in question_lower for kw in DOMAIN_SPORTS_KEYWORDS):
        return DomainType.SPORTS

    if any(kw in question_lower for kw in DOMAIN_POLITICS_KEYWORDS):
        return DomainType.POLITICS

    if any(kw in question_lower for kw in DOMAIN_MACRO_KEYWORDS):
        return DomainType.MACRO

    return DomainType.GENERAL
