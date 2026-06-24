"""Debug script — Diagnóstico de tags en el pipeline Fase 0 → Domain Router.

Objetivo: verificar por qué system_facts llega vacío en el pipeline real.

Investiga:
  1. Qué campos retorna Gamma API para mercados deportivos (raw JSON)
  2. Qué extrae parse_tags() de esos campos
  3. Qué decide classify_domain() con esos tags y la pregunta real
  4. Si el fallback de keywords funciona para las preguntas reales de Polymarket

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/debug_tags_pipeline.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.gamma import fetch_active_markets, parse_tags
from phase1.domain.router import classify_domain, DomainType
from config.constants import (
    DOMAIN_SPORTS_TAGS,
    DOMAIN_MACRO_TAGS,
    DOMAIN_SPORTS_KEYWORDS,
    DOMAIN_MACRO_KEYWORDS,
    REGIME_CRYPTO_KEYWORDS,
)


# ───────────────────────────────────────────────────────────────────
# Helpers de diagnóstico
# ───────────────────────────────────────────────────────────────────

def _show_raw_tag_fields(market: dict) -> None:
    """Muestra todos los campos relacionados con tags/categorías del raw dict."""
    tag_fields = ["tags", "categories", "category", "groupItemTitle", "slug", "eventSlug"]
    found_any = False
    for field in tag_fields:
        val = market.get(field)
        if val is not None:
            print(f"      {field!r}: {val!r}")
            found_any = True
    if not found_any:
        print("      (ningún campo de tags/categoría encontrado)")


def _explain_classification(tags: list[str], question: str) -> DomainType:
    """Clasifica y explica paso a paso por qué se tomó esa decisión."""
    tags_normalized = {t.lower() for t in tags}
    q_lower = question.lower()

    # Step 1: sports tags
    matched_sports_tags = [t for t in DOMAIN_SPORTS_TAGS if t.lower() in tags_normalized]
    if matched_sports_tags:
        print(f"      → [TAG MATCH] SPORTS tags: {matched_sports_tags}")
        return DomainType.SPORTS

    # Step 2: macro tags
    matched_macro_tags = [t for t in DOMAIN_MACRO_TAGS if t.lower() in tags_normalized]
    if matched_macro_tags:
        matched_crypto_kw = [kw for kw in REGIME_CRYPTO_KEYWORDS if kw in q_lower]
        if matched_crypto_kw:
            print(f"      → [TAG MATCH] MACRO tags {matched_macro_tags} + CRYPTO keywords: {matched_crypto_kw}")
            return DomainType.CRYPTO
        print(f"      → [TAG MATCH] MACRO tags: {matched_macro_tags}")
        return DomainType.MACRO

    # Step 3: keyword fallback — crypto
    matched_crypto_kw = [kw for kw in REGIME_CRYPTO_KEYWORDS if kw in q_lower]
    if matched_crypto_kw:
        print(f"      → [KEYWORD FALLBACK] CRYPTO: {matched_crypto_kw}")
        return DomainType.CRYPTO

    # Step 4: keyword fallback — macro
    matched_macro_kw = [kw for kw in DOMAIN_MACRO_KEYWORDS if kw in q_lower]
    if matched_macro_kw:
        print(f"      → [KEYWORD FALLBACK] MACRO: {matched_macro_kw}")
        return DomainType.MACRO

    # Step 5: keyword fallback — sports
    matched_sports_kw = [kw for kw in DOMAIN_SPORTS_KEYWORDS if kw in q_lower]
    if matched_sports_kw:
        print(f"      → [KEYWORD FALLBACK] SPORTS: {matched_sports_kw}")
        return DomainType.SPORTS

    print(f"      → [NO MATCH] GENERAL — tags={tags!r} | no keywords matched")
    print(f"        Tags buscados (sports): {DOMAIN_SPORTS_TAGS}")
    print(f"        Tags buscados (macro):  {DOMAIN_MACRO_TAGS}")
    return DomainType.GENERAL


# ───────────────────────────────────────────────────────────────────
# Main
# ───────────────────────────────────────────────────────────────────

async def main() -> None:
    print("=" * 70)
    print("DEBUG — Tags Pipeline: Gamma API → parse_tags → classify_domain")
    print("=" * 70)

    print("\n[1] Fetching mercados reales de Gamma API...")
    markets = await fetch_active_markets()
    print(f"    {len(markets)} mercados obtenidos")

    # ── SECCIÓN A: Primer mercado completo — ver todos sus campos ──
    print("\n" + "=" * 70)
    print("[A] RAW JSON del primer mercado (todos sus campos)")
    print("=" * 70)
    if markets:
        first = markets[0]
        # Mostrar solo los campos relevantes para no inundar la consola
        relevant_keys = [
            "id", "question", "tags", "categories", "category",
            "groupItemTitle", "slug", "active", "closed",
        ]
        for k in relevant_keys:
            if k in first:
                print(f"  {k}: {first[k]!r}")
        print(f"\n  Todos los keys del mercado: {sorted(first.keys())}")

    # ── SECCIÓN B: Muestra de los primeros 20 mercados — tags brutos vs parseados ──
    print("\n" + "=" * 70)
    print("[B] Primeros 20 mercados: tags raw → parse_tags() → classify_domain()")
    print("=" * 70)

    domain_counts: dict[str, int] = {"CRYPTO": 0, "SPORTS": 0, "MACRO": 0, "GENERAL": 0}

    for i, m in enumerate(markets[:20], 1):
        question = m.get("question") or m.get("groupItemTitle", "")
        tags = parse_tags(m)
        domain = classify_domain(tags, question)
        domain_counts[domain.value] += 1

        print(f"\n  [{i:02d}] {question[:70]}")
        print(f"       tags raw  : {m.get('tags')!r}")
        print(f"       parse_tags: {tags!r}")
        print(f"       domain    : {domain.value}")

    # ── SECCIÓN C: Buscamos específicamente mercados deportivos ──
    print("\n" + "=" * 70)
    print("[C] Mercados que DEBERÍAN ser SPORTS (buscando fútbol/deporte en pregunta)")
    print("=" * 70)

    sports_keywords_search = [
        "barcelona", "madrid", "manchester", "champions", "premier",
        "soccer", "football", "nba", "tennis", "match", "league",
        "world cup", "copa", "serie a", "bundesliga",
    ]

    sports_candidates = [
        m for m in markets
        if any(kw in (m.get("question") or "").lower() for kw in sports_keywords_search)
    ]

    if not sports_candidates:
        print("  ⚠ No se encontraron mercados deportivos en la muestra actual")
        print("  Prueba aumentar SCANNER_MAX_DAYS o buscar en otro momento")
    else:
        print(f"  {len(sports_candidates)} mercados deportivos encontrados\n")
        for m in sports_candidates[:10]:
            question = m.get("question") or m.get("groupItemTitle", "")
            tags = parse_tags(m)
            domain = classify_domain(tags, question)

            print(f"  Q: {question[:70]}")
            print(f"     tags raw  : {m.get('tags')!r}")
            print(f"     parse_tags: {tags!r}")
            _explain_classification(tags, question)
            print()

    # ── SECCIÓN D: Resumen de clasificación de todos los mercados ──
    print("=" * 70)
    print("[D] Clasificación de TODOS los mercados de la muestra")
    print("=" * 70)

    all_domain_counts: dict[str, int] = {"CRYPTO": 0, "SPORTS": 0, "MACRO": 0, "GENERAL": 0}
    for m in markets:
        question = m.get("question") or m.get("groupItemTitle", "")
        tags = parse_tags(m)
        domain = classify_domain(tags, question)
        all_domain_counts[domain.value] += 1

    total = len(markets)
    for domain_name, count in all_domain_counts.items():
        pct = count / total * 100 if total else 0
        print(f"  {domain_name:8s}: {count:4d} ({pct:.1f}%)")
    print(f"  {'TOTAL':8s}: {total:4d}")

    # ── SECCIÓN E: Diagnóstico específico del bug ──
    print("\n" + "=" * 70)
    print("[E] Diagnóstico del bug — ¿qué pasa con tags vacíos?")
    print("=" * 70)

    markets_no_tags = [
        m for m in markets
        if not parse_tags(m)
    ]
    pct_no_tags = len(markets_no_tags) / len(markets) * 100 if markets else 0
    print(f"  Mercados SIN tags: {len(markets_no_tags)}/{len(markets)} ({pct_no_tags:.1f}%)")

    if markets_no_tags:
        print(f"\n  Ejemplos de mercados sin tags (primeros 5):")
        for m in markets_no_tags[:5]:
            question = m.get("question") or ""
            domain = classify_domain([], question)
            print(f"    - [{domain.value}] {question[:70]}")
            print(f"      tags raw: {m.get('tags')!r}")

    # ── SECCIÓN F: Simular el mercado Barcelona vs Newcastle ──
    print("\n" + "=" * 70)
    print("[F] Simulación: mercado Barcelona vs Newcastle con tags vacíos vs llenos")
    print("=" * 70)

    test_question = "Will Barcelona beat Newcastle in the Champions League second leg?"

    print(f"\n  Pregunta: {test_question}")
    print("\n  Caso 1 — tags vacíos (como llega del pipeline real):")
    d1 = _explain_classification([], test_question)
    print(f"  Resultado: {d1.value}")

    print("\n  Caso 2 — tags correctos ['Sports', 'Soccer', 'Champions League']:")
    d2 = _explain_classification(["Sports", "Soccer", "Champions League"], test_question)
    print(f"  Resultado: {d2.value}")

    # ¿Hay alguna keyword de DOMAIN_SPORTS_KEYWORDS que matchee?
    q_lower = test_question.lower()
    print("\n  Keywords de DOMAIN_SPORTS_KEYWORDS que matchean en la pregunta:")
    matched = [kw for kw in DOMAIN_SPORTS_KEYWORDS if kw in q_lower]
    if matched:
        print(f"    Matchean: {matched}")
    else:
        print(f"    ⚠ NINGUNA keyword matchea — GENERAL es el resultado correcto con tags vacíos")
        print(f"    Pregunta lower: {q_lower!r}")
        print(f"    Keywords buscadas: {DOMAIN_SPORTS_KEYWORDS}")

    print("\n" + "=" * 70)
    print("DIAGNÓSTICO COMPLETO")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
