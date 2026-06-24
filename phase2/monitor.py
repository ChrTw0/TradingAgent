from __future__ import annotations

import asyncio
import logging
from datetime import datetime, UTC

from collections import deque

from config.constants import (
    MONITOR_STOP_LOSS_PCT,
    MONITOR_REANALYSIS_PRICE_MOVE,
    MONITOR_KELLY_EXIT_MARGIN,
    MONITOR_SPREAD_GUARD,
    MONITOR_CONFIRMATION_TICKS,
    MONITOR_SPIKE_PCT,
    MONITOR_SPIKE_COOLDOWN_TICKS,
    MONITOR_ADVERSE_DRIFT_PCT,
    MONITOR_ADVERSE_DRIFT_WINDOW_TICKS,
    MONITOR_ADVERSE_DRIFT_COOLDOWN_TICKS,
    REANALYSIS_FALLBACK_7D_TICKS,
    REANALYSIS_FALLBACK_1D_TICKS,
    REANALYSIS_FALLBACK_24H_TICKS,
    REANALYSIS_FALLBACK_1H_TICKS,
    BOUNDARY_VOL_THRESHOLD,
)
from core.models.trade import Trade, TradeResult
from core.enums import TradeResult as TradeResultEnum
from infrastructure.market.polymarket import get_clob_price
from infrastructure.db.sqlite import get_rolling_brier
from phase2.ledger import record_result
from infrastructure.db.sqlite import insert_price_tick
from phase2.position import compute_pnl, hold_or_exit, boundary_vol_scale

logger = logging.getLogger(__name__)


class PositionMonitor:
    """Monitorea una posición abierta hasta su resolución o salida anticipada.

    Responsabilidades:
    - Actualizar PnL no realizado en cada ciclo
    - Detectar cambios materiales que justifiquen re-evaluar con Fase 1
    - Activar circuit breaker si la pérdida diaria supera el límite
    - Registrar el resultado cuando el contrato se resuelve
    """

    def __init__(
        self,
        trade: Trade,
        portfolio_usdc: float,
        poll_interval_seconds: int = 60,
        on_take_profit=None,
        on_stop_loss=None,
        on_reanalysis=None,
    ) -> None:
        self._trade = trade
        self._portfolio_usdc = portfolio_usdc
        self._poll_interval = poll_interval_seconds
        self._stop_event = asyncio.Event()
        # Callbacks opcionales — pipeline los inyecta para actuar ante cada trigger
        self._on_take_profit = on_take_profit    # async def (trade, current_price)
        self._on_stop_loss = on_stop_loss        # async def (trade, current_price)
        self._on_reanalysis = on_reanalysis      # async def (trade, current_price) — trigger 1: movimiento de precio
        self._on_spike = None                    # async def (trade, current_price, pct_gain, pnl) — inyectado por pipeline
        self._on_adverse_drift = None            # async def (trade, current_price, pct_drop, pnl) — inyectado por pipeline
        self._on_periodic_reanalysis = None      # async def (trade, trigger_reason) — trigger 2/3: boundary+drift o fallback temporal
        # Precio de referencia para detectar movimientos ≥ MONITOR_REANALYSIS_PRICE_MOVE
        self._reanalysis_anchor_price: float | None = None
        # Contador fallback re-análisis periódico (Trigger 3 — Le 2026 + Hsieh 2018)
        self._reanalysis_ticks: int = 0
        # Flag para evitar doble disparo de re-análisis en el mismo tick (Trigger 2 + Trigger 3 simultáneos)
        self._reanalysis_fired_this_tick: bool = False
        # Precio del tick anterior — necesario para detectar convergencia en hold_or_exit
        self._prev_price: float | None = None
        # Contadores de confirmación — requieren N ticks consecutivos antes de actuar
        # Previene false triggers por bid momentáneo ruidoso (spread volatility)
        self._stop_loss_streak: int = 0
        self._exit_streak: int = 0
        # Cooldown spike — evita spam de alertas consecutivas
        self._spike_ticks_since_last: int = MONITOR_SPIKE_COOLDOWN_TICKS  # listo desde el inicio
        # Rolling buffer de precios para adverse drift — ventana de N ticks
        self._price_window: deque[float] = deque(maxlen=MONITOR_ADVERSE_DRIFT_WINDOW_TICKS)
        self._adverse_drift_ticks_since_last: int = MONITOR_ADVERSE_DRIFT_COOLDOWN_TICKS  # listo desde el inicio

    async def run(self) -> TradeResult | None:
        """Loop de monitoreo hasta resolución o stop externo.

        Returns:
            TradeResult si se resolvió, None si se detuvo externamente.
        """
        logger.info("Monitor started | trade=%s | market=%s", self._trade.trade_id, self._trade.market_id)

        while not self._stop_event.is_set():
            try:
                result = await self._check_position()
                if result:
                    record_result(result)
                    return result

                await asyncio.sleep(self._poll_interval)

            except Exception as e:
                logger.error("Monitor error for trade=%s: %s", self._trade.trade_id, e)
                await asyncio.sleep(self._poll_interval)

        return None

    def stop(self) -> None:
        self._stop_event.set()

    async def _check_position(self) -> TradeResult | None:
        """Obtiene estado actual del mercado y evalúa condiciones de salida."""
        try:
            book = await get_clob_price(self._trade.market_id)
        except Exception as e:
            logger.warning("Could not fetch price for %s: %s", self._trade.market_id, e)
            return None

        # Dos precios con propósitos distintos:
        # - mid_price: valoración continua — Kelly edge, convergencia Le, resolución natural
        # - exit_price: precio real de salida — PnL realizable si vendemos ahora (best_bid)
        #   Para tokens con spread ancho (ej: 4¢ tokens), mid y bid difieren hasta 20%.
        #   Usar mid como PnL de salida infla las ganancias y dispara exits prematuros.
        current_price = book.mid_price
        exit_price = book.best_bid if book.best_bid > 0 else current_price
        pnl_unrealized = self._compute_pnl(exit_price)

        # Resolución natural: precio colapsa a 0 o sube a 1
        if current_price >= 0.98:
            return self._build_result(TradeResultEnum.WIN, resolution_price=1.0, pnl_net=pnl_unrealized)
        if current_price <= 0.02:
            return self._build_result(TradeResultEnum.LOSS, resolution_price=0.0, pnl_net=-self._trade.sizing_usdc)

        # --- Spread guard (Bug 6) ---
        # Si el spread supera el umbral, el mid_price no es fiable (libro vacío o roto).
        # Polymarket usa este mismo umbral internamente. Saltamos toda la lógica de exit
        # este tick para no actuar sobre precios basura.
        if book.spread > MONITOR_SPREAD_GUARD:
            logger.warning(
                "Spread guard | trade=%s | spread=%.4f > %.2f — skip exit logic this tick",
                self._trade.trade_id[:8], book.spread, MONITOR_SPREAD_GUARD,
            )
            self._stop_loss_streak = 0
            self._exit_streak = 0
            self._prev_price = current_price
            return None

        # hours_remaining — calculado una vez, reutilizado por hold_or_exit y re-análisis
        hours_remaining = (
            (self._trade.resolution_date - datetime.now(UTC)).total_seconds() / 3600
            if self._trade.resolution_date is not None
            else 999.0  # fallback para trades legacy sin fecha
        )

        # --- hold_or_exit (Meister + Le + Dalen + Maresca) ---
        # Solo activo desde el segundo tick (necesita prev_price para convergencia Le).
        # N-tick confirmation (Bug 7): requiere MONITOR_CONFIRMATION_TICKS consecutivos
        # de señal EXIT antes de vender — previene false exits por bid momentáneo ruidoso.
        # exit_price (best_bid) se pasa para que pnl_actual refleje ganancia realizable real.
        decision: str | None = None
        reason: str | None = None
        if self._prev_price is not None and self._on_take_profit:
            decision, reason = hold_or_exit(
                self._trade, exit_price, self._prev_price, hours_remaining
            )
            logger.info(
                "HOLD_OR_EXIT | trade=%s | decision=%s | streak=%d | %s",
                self._trade.trade_id[:8], decision, self._exit_streak, reason,
            )
            if decision == "EXIT":
                self._exit_streak += 1
                if self._exit_streak >= MONITOR_CONFIRMATION_TICKS:
                    self._exit_streak = 0
                    await self._on_take_profit(self._trade, current_price)
                    self._prev_price = current_price
                    return None
            else:
                self._exit_streak = 0

        self._prev_price = current_price

        # Bug 4: verificar stop_event antes de continuar — el callback de hold_or_exit
        # puede haber iniciado una venta en background y seteado el stop_event.
        if self._stop_event.is_set():
            return None

        self._reanalysis_fired_this_tick = False
        await self._check_stop_loss(exit_price, pnl_unrealized)
        await self._check_reanalysis(current_price)       # trigger 1: movimiento de precio ≥ 20pp
        await self._check_spike(current_price, pnl_unrealized)
        await self._check_adverse_drift(current_price, pnl_unrealized)
        # Trigger 2: boundary + adverse drift activo simultáneamente (Dalen 2025 + Kyle 1985)
        await self._check_boundary_drift_reanalysis(current_price, hours_remaining)
        # Trigger 3: fallback temporal adaptativo (Le 2026 + Hsieh 2018)
        await self._check_fallback_reanalysis(hours_remaining)

        logger.debug(
            "Monitor | trade=%s | mid=%.4f | bid=%.4f | pnl_realizable=%.2f",
            self._trade.trade_id, current_price, exit_price, pnl_unrealized,
        )

        # Registrar tick en price_history para análisis post-facto
        try:
            insert_price_tick(
                trade_id=self._trade.trade_id,
                mid_price=current_price,
                best_bid=exit_price,
                best_ask=book.best_ask,
                pnl_unrealized=pnl_unrealized,
                hold_decision=decision,
                hold_reason=reason,
            )
        except Exception as e:
            logger.warning("price_history insert failed | trade=%s | %s", self._trade.trade_id[:8], e)

        return None

    async def _check_stop_loss(self, current_price: float, pnl_unrealized: float) -> None:
        """Dispara stop loss si pérdida ≥ MONITOR_STOP_LOSS_PCT del sizing.

        Modo AUTO: vende inmediatamente.
        Modo MANUAL (default): pide confirmación por Telegram antes de vender.
        """
        if not self._on_stop_loss:
            return

        threshold = -self._trade.sizing_usdc * MONITOR_STOP_LOSS_PCT

        if pnl_unrealized <= threshold:
            self._stop_loss_streak += 1
            logger.info(
                "STOP LOSS candidate | trade=%s | pnl=%.2f <= threshold=%.2f | streak=%d/%d",
                self._trade.trade_id, pnl_unrealized, threshold,
                self._stop_loss_streak, MONITOR_CONFIRMATION_TICKS,
            )
            if self._stop_loss_streak >= MONITOR_CONFIRMATION_TICKS:
                self._stop_loss_streak = 0
                await self._on_stop_loss(self._trade, current_price, pnl_unrealized)
        else:
            self._stop_loss_streak = 0

    async def _check_reanalysis(self, current_price: float) -> None:
        """Dispara re-análisis si precio se aleja ≥ MONITOR_REANALYSIS_PRICE_MOVE del ancla."""
        if not self._on_reanalysis:
            return

        if self._reanalysis_anchor_price is None:
            self._reanalysis_anchor_price = current_price
            return

        price_move = abs(current_price - self._reanalysis_anchor_price)
        if price_move >= MONITOR_REANALYSIS_PRICE_MOVE:
            logger.info(
                "REANALYSIS trigger | trade=%s | anchor=%.4f | current=%.4f | move=%.2fpp",
                self._trade.trade_id, self._reanalysis_anchor_price,
                current_price, price_move * 100,
            )
            # Actualizar ancla para no disparar dos veces por el mismo movimiento
            self._reanalysis_anchor_price = current_price
            await self._on_reanalysis(self._trade, current_price)

    async def _check_spike(self, current_price: float, pnl_unrealized: float) -> None:
        """Notifica si el precio subió ≥ MONITOR_SPIKE_PCT desde la entrada en dirección favorable.

        Solo avisa — no vende. El usuario decide manualmente.
        Cooldown de MONITOR_SPIKE_COOLDOWN_TICKS entre alertas para evitar spam.
        """
        if not self._on_spike:
            return

        self._spike_ticks_since_last += 1
        if self._spike_ticks_since_last < MONITOR_SPIKE_COOLDOWN_TICKS:
            return

        entry = self._trade.entry_price
        if entry <= 0:
            return

        pct_gain = (current_price - entry) / entry
        if pct_gain >= MONITOR_SPIKE_PCT:
            self._spike_ticks_since_last = 0
            logger.info(
                "SPIKE detected | trade=%s | entry=%.3f | current=%.3f | gain=+%.0f%%",
                self._trade.trade_id[:8], entry, current_price, pct_gain * 100,
            )
            await self._on_spike(self._trade, current_price, pct_gain, pnl_unrealized)

    async def _check_adverse_drift(self, current_price: float, pnl_unrealized: float) -> None:
        """Notifica si el precio cayó ≥ MONITOR_ADVERSE_DRIFT_PCT desde el máximo reciente.

        Detecta la firma de informed sellers liquidando gradualmente (Kyle 1985):
        una caída sostenida en la ventana de N ticks indica que el mercado sabe algo
        que el News Analyst no encontró. No vende — pide confirmación al usuario.
        Cooldown de MONITOR_ADVERSE_DRIFT_COOLDOWN_TICKS entre alertas.
        """
        if not self._on_adverse_drift:
            return

        self._price_window.append(current_price)
        self._adverse_drift_ticks_since_last += 1

        if self._adverse_drift_ticks_since_last < MONITOR_ADVERSE_DRIFT_COOLDOWN_TICKS:
            return
        if len(self._price_window) < 2:
            return

        window_max = max(self._price_window)
        if window_max <= 0:
            return

        pct_drop = (window_max - current_price) / window_max
        if pct_drop >= MONITOR_ADVERSE_DRIFT_PCT:
            self._adverse_drift_ticks_since_last = 0
            logger.info(
                "ADVERSE DRIFT detected | trade=%s | window_max=%.3f | current=%.3f | drop=%.0f%%",
                self._trade.trade_id[:8], window_max, current_price, pct_drop * 100,
            )
            await self._on_adverse_drift(self._trade, current_price, pct_drop, pnl_unrealized)

    async def _check_boundary_drift_reanalysis(self, current_price: float, hours_remaining: float) -> None:
        """Trigger 2 — Re-análisis inmediato si boundary + adverse drift simultáneos.

        Dalen (2025): S'(p) < BOUNDARY_VOL_THRESHOLD → régimen jump-dominated.
        Kyle (1985): caída sostenida = firma de informed sellers.
        Combinación: mercado en boundary Y cayendo → alta probabilidad de información
        no pública siendo descontada. Re-analizar antes de que el precio colapse.

        Solo dispara si no hay ya un re-análisis activo este tick (evita doble disparo).
        """
        if not self._on_periodic_reanalysis or self._reanalysis_fired_this_tick:
            return

        vol_scale = boundary_vol_scale(current_price)
        in_boundary = vol_scale < BOUNDARY_VOL_THRESHOLD

        # Adverse drift activo: ventana tiene suficientes ticks y cayó ≥ threshold
        if not in_boundary or len(self._price_window) < 2:
            return

        window_max = max(self._price_window)
        if window_max <= 0:
            return
        pct_drop = (window_max - current_price) / window_max
        adverse_drift_active = pct_drop >= MONITOR_ADVERSE_DRIFT_PCT

        if adverse_drift_active:
            self._reanalysis_fired_this_tick = True
            trigger = (
                f"boundary+drift: S'={vol_scale:.4f} < {BOUNDARY_VOL_THRESHOLD} "
                f"y caída {pct_drop * 100:.0f}% en ventana con {hours_remaining:.1f}h restantes"
            )
            logger.info(
                "REANALYSIS trigger 2 (boundary+drift) | trade=%s | %s",
                self._trade.trade_id[:8], trigger,
            )
            await self._on_periodic_reanalysis(self._trade, trigger)

    async def _check_fallback_reanalysis(self, hours_remaining: float) -> None:
        """Trigger 3 — Re-análisis periódico adaptativo al horizonte temporal.

        Le (2026) + Hsieh (2018): el intervalo óptimo escala con hours_remaining.
        Cerca de resolución, nueva información tiene mayor valor → más frecuente.
        Bins alineados con la tabla θ̂ de Le para coherencia conceptual.

        Solo dispara si no hay ya un re-análisis activo este tick.
        """
        if not self._on_periodic_reanalysis or self._reanalysis_fired_this_tick:
            return

        self._reanalysis_ticks += 1
        interval = _fallback_interval_ticks(hours_remaining)

        if self._reanalysis_ticks >= interval:
            self._reanalysis_ticks = 0
            self._reanalysis_fired_this_tick = True
            trigger = (
                f"fallback periódico: cada {interval} ticks (~{interval // 60}h) "
                f"con {hours_remaining:.1f}h restantes"
            )
            logger.info(
                "REANALYSIS trigger 3 (fallback) | trade=%s | interval=%d ticks | h=%.1f",
                self._trade.trade_id[:8], interval, hours_remaining,
            )
            await self._on_periodic_reanalysis(self._trade, trigger)

    def _compute_pnl(self, current_price: float) -> float:
        """PnL no realizado basado en precio actual vs precio de entrada."""
        return compute_pnl(self._trade, current_price)

    def _build_result(
        self,
        result: TradeResultEnum,
        resolution_price: float,
        pnl_net: float,
    ) -> TradeResult:
        return TradeResult(
            trade_id=self._trade.trade_id,
            market_id=self._trade.market_id,
            result=result.value,
            resolution_price=resolution_price,
            pnl_gross=pnl_net + self._trade.fees_paid,
            pnl_net=pnl_net,
            fees_total=self._trade.fees_paid,
            timestamp_resolution=datetime.now(UTC),
        )


def _fallback_interval_ticks(hours_remaining: float) -> int:
    """Intervalo de re-análisis fallback adaptativo según horizonte temporal.

    Alineado con bins θ̂ de Le (2026) — coherencia conceptual con recalibración.
    Con poll_interval=60s: 1440 ticks = 24h, 720 = 12h, 240 = 4h, 20 = 20min.

    Args:
        hours_remaining: Horas hasta resolución del contrato.

    Returns:
        Número de ticks entre re-análisis periódicos.
    """
    if hours_remaining > 168.0:   # > 7 días
        return REANALYSIS_FALLBACK_7D_TICKS
    if hours_remaining > 24.0:    # 1-7 días
        return REANALYSIS_FALLBACK_1D_TICKS
    if hours_remaining > 1.0:     # 1-24 horas
        return REANALYSIS_FALLBACK_24H_TICKS
    return REANALYSIS_FALLBACK_1H_TICKS  # < 1 hora
