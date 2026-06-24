"""Aritmética de posición centralizada — lógica YES/NO en un único lugar.

Todas las funciones son puras (sin side effects) y trabajan con los modelos
Signal y Trade del core. Cualquier módulo que necesite calcular precio,
probabilidad, PnL o Kelly exit debe importar desde aquí.

SRP: este módulo es la única fuente de verdad para la dirección de la apuesta.

Literatura implementada:
- Meister (2024) arXiv:2412.14144 — Kelly correcto para contratos binarios [0,1]
- Le (2026) arXiv:2602.19520 — Recalibración por dominio × horizonte temporal
- Dalen (2025) arXiv:2510.15205 — Sensibilidad al boundary (régimen jump-dominated)
- Maresca (2026) arXiv:2602.21091 — Costo de oportunidad de holdear
"""
from __future__ import annotations

import math

from config.constants import (
    THETA_HAT,
    BOUNDARY_VOL_THRESHOLD,
    KELLY_EDGE_DECAY_THRESHOLD,
    RISK_FREE_RATE_ANNUAL,
    LONGSHOT_CRITICAL_HOURS,
)
from core.models.signal import Signal
from core.models.trade import Trade


def token_price(signal: Signal) -> float:
    """Precio del token apostado según la dirección de la señal.

    - YES: compramos token YES → precio = market_probability
    - NO:  compramos token NO  → precio = 1 - market_probability

    Args:
        signal: Señal de Fase 1.

    Returns:
        Precio del token en [0, 1].
    """
    if signal.action == "YES":
        return signal.market_probability
    return 1.0 - signal.market_probability


def token_prob(signal: Signal) -> float:
    """Probabilidad estimada del outcome apostado.

    - YES: prob estimada de que el evento ocurra     = estimated_probability
    - NO:  prob estimada de que el evento NO ocurra  = 1 - estimated_probability

    Args:
        signal: Señal de Fase 1.

    Returns:
        Probabilidad en [0, 1].
    """
    if signal.action == "YES":
        return signal.estimated_probability
    return 1.0 - signal.estimated_probability


def kelly_exit_price(trade: Trade) -> float:
    """Precio del token al que el edge Kelly se agota — umbral de take profit.

    El Kelly exit ocurre cuando el precio de mercado converge a nuestra
    estimación de probabilidad del token apostado:
    - YES: exit cuando token YES >= est_prob         (mercado sube a nuestra est.)
    - NO:  exit cuando token NO  >= 1 - est_prob     (mercado baja prob del evento)

    Args:
        trade: Trade abierto con estimated_probability y action.

    Returns:
        Precio umbral. Si estimated_probability es None retorna 1.0 (nunca dispara).
    """
    if trade.estimated_probability is None:
        return 1.0  # sin estimación → fallback legacy en monitor
    if trade.action == "YES":
        return trade.estimated_probability
    return 1.0 - trade.estimated_probability


def compute_pnl(trade: Trade, current_price: float) -> float:
    """PnL no realizado de una posición abierta.

    Para ambas direcciones, el PnL aumenta cuando el precio del token
    apostado sube respecto al precio de entrada:
    - YES: token YES sube → ganamos
    - NO:  token NO  sube (prob del evento baja) → ganamos

    El precio en Trade.entry_price siempre es el precio del token comprado
    (ya corregido para NO en executor.py), por lo que la fórmula es simétrica.

    Args:
        trade:         Trade abierto.
        current_price: Precio actual del token (mismo token que entry_price).

    Returns:
        PnL en USDC (positivo = ganancia, negativo = pérdida).
    """
    contracts = trade.sizing_usdc / trade.entry_price
    return (current_price - trade.entry_price) * contracts - trade.fees_paid


def kelly_fraction(p_market: float, p_belief: float) -> float:
    """Meister (2024) arXiv:2412.14144 — f* = (Q-P)/(1+Q).

    Kelly correcto para contratos binarios [0,1] donde el precio del contrato
    es el costo por unidad y el payout es 1.0. Ambos argumentos adimensionales.

    A diferencia de la fórmula deportiva (b*p-q)/b, esta es exacta para el
    rango [0,1] porque incorpora correctamente los log-odds del mercado.

    Args:
        p_market: Precio actual del contrato (probabilidad implícita del mercado).
        p_belief: Probabilidad estimada propia.

    Returns:
        Fracción óptima de Kelly en [0,1]. Negativo si no hay edge.
    """
    if p_market <= 0.0 or p_market >= 1.0 or p_belief <= 0.0 or p_belief >= 1.0:
        return 0.0
    P = p_market / (1.0 - p_market)   # log-odds del mercado
    Q = p_belief / (1.0 - p_belief)   # log-odds de la creencia propia
    return (Q - P) / (1.0 + Q)


def _get_theta_hat(domain: str, hours: float) -> float:
    """Selecciona θ̂ de la Tabla 3 de Le (2026) según dominio y horizonte en HORAS."""
    table = THETA_HAT.get(domain, THETA_HAT["default"])
    if hours <= 1.0:   return table["0-1h"]
    if hours <= 24.0:  return table["1-24h"]
    if hours <= 168.0: return table["1d-7d"]   # 7 * 24
    return table["7d+"]


def recalibrate_price(p_market: float, domain: str, hours_remaining: float) -> float:
    """Le (2026) arXiv:2602.19520 — p* = p^θ / (p^θ + (1-p)^θ).

    Precio recalibrado según el bias empírico del mercado colectivo por dominio
    y horizonte temporal. θ̂ > 1 comprime precios extremos hacia 0.5 en mercados
    que sobreestiman tail events. θ̂ < 1 los expande (mercados subconfidentes).

    Args:
        p_market:        Precio actual del contrato [0,1].
        domain:          Dominio Le: Politics/Sports/Crypto/Finance/default.
        hours_remaining: Horas hasta resolución — HORAS, no días.

    Returns:
        Precio recalibrado p* en [0,1].
    """
    if p_market <= 0.0 or p_market >= 1.0:
        return p_market
    theta = _get_theta_hat(domain, hours_remaining)
    p_t = p_market ** theta
    q_t = (1.0 - p_market) ** theta
    return p_t / (p_t + q_t)


def boundary_vol_scale(p: float) -> float:
    """Dalen (2025) arXiv:2510.15205 — S'(x) = p*(1-p).

    Sensibilidad del precio del contrato a shocks en el espacio log-odds.
    Máximo en p=0.5 (S'=0.25). Cercano a 0 en los extremos → régimen
    jump-dominated: solo eventos discretos (noticias, resolución) mueven el precio,
    no el drift continuo.

    Args:
        p: Precio actual del contrato [0,1].

    Returns:
        Escala de volatilidad en [0, 0.25].
    """
    return p * (1.0 - p)


def opportunity_cost_usdc(sizing_usdc: float, hours_remaining: float) -> float:
    """Maresca (2026) arXiv:2602.21091 — ψ = (e^(r*T) - 1) / e^(r*T).

    Costo de oportunidad de mantener capital inmovilizado en la posición.
    T se convierte a AÑOS dividiendo por 8760 (365*24) para usar con tasa anual.

    Args:
        sizing_usdc:     Capital inmovilizado en USDC.
        hours_remaining: Horas hasta resolución — HORAS, no días.

    Returns:
        Costo de oportunidad en USDC.
    """
    T_years = hours_remaining / 8760.0          # horas → años (365*24)
    theta = math.exp(RISK_FREE_RATE_ANNUAL * T_years) - 1.0
    psi = theta / (1.0 + theta)
    return psi * sizing_usdc


def hold_or_exit(
    trade: Trade,
    current_price: float,
    prev_price: float,
    hours_remaining: float,
) -> tuple[str, str]:
    """Decisión hold/exit combinando Meister + Le + Dalen + Maresca.

    Evalúa 4 criterios de exit y 2 criterios de hold en orden de prioridad.
    Todos los cálculos son adimensionales o en USDC — sin conversiones implícitas.

    Args:
        trade:            Trade abierto con domain y estimated_probability.
        current_price:    Precio actual del token (mid_price CLOB).
        prev_price:       Precio del tick anterior — para detectar convergencia.
        hours_remaining:  Horas hasta resolución. HORAS explícitas, no días.

    Returns:
        (decision, reason)
        decision: 'HOLD' | 'EXIT'
        reason:   descripción matemática con valores para el log.
    """
    if trade.estimated_probability is None:
        return "HOLD", "no estimated_probability — usando kelly_exit_price legacy"

    # Perspectiva correcta: estimated_probability siempre está en perspectiva YES.
    # Para trades NO, la creencia es que el evento NO ocurre → 1 - estimated_probability.
    # Centralizado aquí igual que token_prob(signal) en la entrada — fuente única de verdad.
    p_belief = trade.estimated_probability if trade.action == "YES" else 1.0 - trade.estimated_probability

    # ── Meister: ratio de edge Kelly restante ─────────────────────────────
    f_entry = kelly_fraction(trade.entry_price, p_belief)
    f_now   = kelly_fraction(current_price,     p_belief)
    edge_ratio = (f_now / f_entry) if f_entry > 1e-9 else 0.0

    # ── Le: recalibración y convergencia ──────────────────────────────────
    p_recal_now  = recalibrate_price(current_price, trade.domain, hours_remaining)
    p_recal_prev = recalibrate_price(prev_price,    trade.domain, hours_remaining + 1.0)
    convergiendo = p_recal_now > p_recal_prev  # p* sube → mercado se acerca a est_prob

    # ── Dalen: régimen boundary ───────────────────────────────────────────
    vol_scale   = boundary_vol_scale(current_price)
    in_boundary = vol_scale < BOUNDARY_VOL_THRESHOLD  # S'(x) < 0.09 → p < ~10%

    # ── Maresca: costo de oportunidad ────────────────────────────────────
    contracts       = trade.sizing_usdc / trade.entry_price
    profit_restante = (kelly_exit_price(trade) - current_price) * contracts
    opp_cost        = opportunity_cost_usdc(trade.sizing_usdc, hours_remaining)
    vale_holdear    = profit_restante > opp_cost

    # ── PnL actual ────────────────────────────────────────────────────────
    pnl_actual = compute_pnl(trade, current_price)

    # ── EXITS (en orden de prioridad) ────────────────────────────────────

    # EXIT 1 — Meister: edge Kelly agotado (el mercado ya incorporó tu información)
    if edge_ratio < KELLY_EDGE_DECAY_THRESHOLD:
        return "EXIT", (
            f"Meister: edge_ratio={edge_ratio:.2f} < {KELLY_EDGE_DECAY_THRESHOLD} "
            f"(f*_entry={f_entry:.3f} f*_now={f_now:.3f})"
        )

    # EXIT 2 — Dalen+Le+tiempo: boundary + mercado diverge + ventana crítica
    # El mercado colectivo (θ̂) no confirma tu tesis y el tiempo es insuficiente
    # para que un jump discreto ocurra antes del vencimiento
    if in_boundary and not convergiendo and hours_remaining < LONGSHOT_CRITICAL_HOURS:
        return "EXIT", (
            f"Dalen+Le: boundary S'={vol_scale:.4f} + mercado diverge "
            f"p*={p_recal_now:.4f}↘ con {hours_remaining:.1f}h restantes"
        )

    # EXIT 3 — Maresca+Dalen: ganancia realizable ya cubre el costo de oportunidad restante
    # Complementario a EXIT 4: EXIT 3 mira lo ya ganado, EXIT 4 lo que falta ganar.
    # Umbral = opportunity_cost_usdc — consistencia con Maresca (2026) sin constantes arbitrarias.
    if in_boundary and pnl_actual >= opp_cost and hours_remaining < LONGSHOT_CRITICAL_HOURS:
        return "EXIT", (
            f"Maresca+Dalen: pnl={pnl_actual:.2f} >= opp_cost={opp_cost:.4f} USDC "
            f"en boundary con {hours_remaining:.1f}h — ganancia cubre costo de esperar"
        )

    # EXIT 4 — Maresca: costo de oportunidad supera profit restante esperado
    if not vale_holdear:
        return "EXIT", (
            f"Maresca: profit_restante={profit_restante:.2f} < opp_cost={opp_cost:.4f} USDC"
        )

    # ── HOLDS ─────────────────────────────────────────────────────────────

    # HOLD 1 — Le+Meister: convergencia activa con edge intacto
    # El mercado se está moviendo hacia tu estimación — el edge se está realizando
    if convergiendo and edge_ratio > KELLY_EDGE_DECAY_THRESHOLD:
        return "HOLD", (
            f"Le+Meister: convergencia activa p*={p_recal_prev:.4f}→{p_recal_now:.4f} "
            f"edge_ratio={edge_ratio:.2f}"
        )

    # HOLD 2 — default: ningún criterio de exit disparado
    return "HOLD", (
        f"default: edge_ratio={edge_ratio:.2f} S'={vol_scale:.4f} "
        f"convergiendo={convergiendo} h={hours_remaining:.1f}"
    )


def max_theoretical_pnl(trade: Trade) -> float:
    """PnL máximo teórico si el token resuelve a 1.0.

    Usado como referencia para el fallback legacy de take profit
    cuando estimated_probability no está disponible.

    Args:
        trade: Trade abierto.

    Returns:
        PnL máximo en USDC.
    """
    contracts = trade.sizing_usdc / trade.entry_price
    return (1.0 - trade.entry_price) * contracts
