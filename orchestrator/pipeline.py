from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone, timedelta

from config.settings import settings
from config.constants import (
    MIN_CONFIDENCE,
    MIN_EDGE,
    AUTO_EXECUTE_CONFIDENCE,
    GREY_ZONE_LOW,
    GREY_ZONE_HIGH,
    SCANNER_INTERVAL_SECONDS,
    SCANNER_MIN_DAYS,
    MAX_TRADES_PER_DAY,
    MAX_DAILY_LOSS_PCT,
    MIN_TRADE_SIZE_USDC,
    MONITOR_SPIKE_AUTO_SELL_PRICE,
    MONITOR_SPIKE_AUTO_SELL_HOURS,
    STALENESS_MAX_PRICE_MOVE,
)
from core.models.market import Market
from core.models.regime import RegimeMultipliers
from core.models.signal import Signal
from core.exceptions import (
    PreTradeValidationError,
    ExecutionError,
    CircuitBreakerError,
)
from phase1.graph import run_phase1
from phase2.validator import validate
from phase2.sizing import compute_sizing
from phase2.executor import execute, abort, sell_position
from phase2.position import compute_pnl
from phase2.shock_guard import ShockGuard
from phase2.monitor import PositionMonitor
from phase2.ledger import record_result
from core.models.trade import TradeResult
from core.enums import TradeResult as TradeResultEnum
from bot.handlers.approval import request_approval, APPROVED, WAIT_30
from bot.notifications import (
    notify_trade_executed,
    notify_trade_aborted,
    notify_circuit_breaker,
    notify_take_profit,
    notify_stop_loss,
    notify_reanalysis,
    notify_reanalysis_result,
    request_stop_loss_confirm,
    request_position_action,
    PA_SELL,
    PA_HOLD,
    SL_CONFIRMED,
)
from infrastructure.db.sqlite import init_db as init_sqlite, upsert_watching, get_db
from infrastructure.market.polymarket import get_balance, get_clob_price
from utils.trade_logger import log_cycle_json
from infrastructure.db.duckdb import init_db as init_duckdb
from phase0.scanner import run_scan
from phase0.queue import pop_next, mark_done, mark_failed, pending_count, reset_stale_processing
from phase0.models import MarketCandidate

logger = logging.getLogger(__name__)


async def run_cycle(
    market: Market,
    portfolio_usdc: float,
    fee_rate: float,
    multipliers: RegimeMultipliers,
    current_exposure_usdc: float = 0.0,
) -> None:
    """Ejecuta un ciclo completo Fase 1 → 2 para un mercado y lanza monitor en background.

    Fase 3 (evaluación + memoria) se dispara desde los callbacks del monitor
    cuando el contrato resuelve o se activa un take profit / stop loss.

    Args:
        market:               Mercado a analizar.
        portfolio_usdc:       Capital total disponible.
        fee_rate:             Tasa de fee del mercado.
        multipliers:          Multiplicadores Kelly activos.
        current_exposure_usdc: Exposición total actual en posiciones abiertas.
    """
    logger.info("Cycle start | market=%s", market.market_id)

    # --- FASE 1: Razonamiento ---
    phase1_state = await run_phase1(market, multipliers)
    signal: Signal | None = phase1_state.signal

    if not signal:
        logger.info("Cycle abort: no signal | market=%s", market.market_id)
        return None

    if signal.action == "WAIT":
        upsert_watching(
            market_id=market.market_id,
            wait_price=market.current_price_yes,
            wait_reason=signal.reasoning[:500],
        )
        logger.info("WAIT queued for watching | market=%s | price=%.4f", market.market_id, market.current_price_yes)
        return None

    if signal.confidence < MIN_CONFIDENCE:
        logger.info("Cycle abort: confidence %.2f < minimum | market=%s", signal.confidence, market.market_id)
        await notify_trade_aborted(signal, f"Confidence {signal.confidence:.2f} below minimum {MIN_CONFIDENCE}")
        return None

    # --- Filtro rápido: edge mínimo antes de pedir aprobación ---
    if signal.edge < MIN_EDGE:
        logger.info("Cycle abort: edge %.3f < minimum %.3f | market=%s", signal.edge, MIN_EDGE, market.market_id)
        await notify_trade_aborted(signal, f"Edge {signal.edge:.3f} below minimum {MIN_EDGE}")
        return None

    # --- Zona gris: pedir aprobación humana ---
    if GREY_ZONE_LOW <= signal.confidence < GREY_ZONE_HIGH:
        decision = await request_approval(signal)
        if decision != APPROVED:
            await notify_trade_aborted(signal, f"User decision: {decision}")
            return None

    # --- FASE 2: Sizing y validación ---
    sizing = compute_sizing(signal, phase1_state.regime, portfolio_usdc, fee_rate)

    if sizing.abort:
        log_cycle_json(
            cycle_id=phase1_state.cycle_id,
            market_id=market.market_id,
            question=market.question,
            phase1_state=phase1_state,
            sizing=sizing,
            abort_reason=sizing.abort_reason,
        )
        await notify_trade_aborted(signal, sizing.abort_reason)
        return None

    try:
        validate(
            signal=signal,
            market=market,
            portfolio_usdc=portfolio_usdc,
            current_exposure_usdc=current_exposure_usdc,
            proposed_sizing_usdc=sizing.sizing_usdc,
            estimated_fees=sizing.estimated_fees,
            estimated_profit=sizing.estimated_profit,
        )
    except PreTradeValidationError as e:
        log_cycle_json(
            cycle_id=phase1_state.cycle_id,
            market_id=market.market_id,
            question=market.question,
            phase1_state=phase1_state,
            sizing=sizing,
            abort_reason=str(e),
        )
        await notify_trade_aborted(signal, str(e))
        return None

    # --- FASE 2: Ejecución + Shock Guard + Monitor en paralelo ---
    try:
        trade = await execute(signal, sizing, phase1_state.cycle_id, market)
        log_cycle_json(
            cycle_id=phase1_state.cycle_id,
            market_id=market.market_id,
            question=market.question,
            phase1_state=phase1_state,
            sizing=sizing,
            order_response={"order_id": trade.trade_id, "action": trade.action,
                            "price": trade.entry_price, "size": trade.sizing_usdc,
                            "status": trade.status},
        )
        await notify_trade_executed(trade, signal)
    except ExecutionError as e:
        await notify_trade_aborted(signal, str(e))
        return None

    shock_guard = ShockGuard(trade)
    monitor = PositionMonitor(
        trade,
        portfolio_usdc,
        on_reanalysis=_make_reanalysis_callback(trade),
    )
    # Inyectar callbacks con stop functions ahora que monitor y shock_guard existen
    monitor._on_take_profit = _make_take_profit_callback(trade, monitor.stop, shock_guard.stop)
    monitor._on_stop_loss = _make_stop_loss_callback(trade, monitor.stop, shock_guard.stop)
    monitor._on_spike = _make_spike_callback(trade, monitor.stop, shock_guard.stop)
    monitor._on_adverse_drift = _make_adverse_drift_callback(trade, monitor.stop, shock_guard.stop)
    monitor._on_periodic_reanalysis = _make_periodic_reanalysis_callback(trade, market, monitor.stop, shock_guard.stop)

    # Monitor y ShockGuard corren en background — no bloquean el pipeline.
    # run_cycle retorna inmediatamente después de lanzar las tasks.
    # Las tasks viven hasta que el monitor las detiene (stop_event) o el contrato resuelve.
    asyncio.create_task(shock_guard.run(), name=f"shock_{trade.trade_id[:8]}")
    asyncio.create_task(monitor.run(), name=f"monitor_{trade.trade_id[:8]}")

    logger.info(
        "Background monitor launched | trade=%s | market=%s",
        trade.trade_id, trade.market_id,
    )
    # Fase 3 (evaluación + memoria) se ejecuta cuando el contrato resuelve — ver _run_phase3_on_resolution()
    # run_cycle retorna None inmediatamente para liberar el pipeline
    return None


async def _execute_sell_with_record(
    trade,
    current_price: float,
    result_enum: TradeResultEnum,
    notify_fn,
    monitor_stop=None,
    shock_stop=None,
) -> bool:
    """Ejecuta venta, persiste resultado en DB, notifica y detiene monitor/shock.

    Reutilizable por take_profit, stop_loss, spike sell y adverse drift sell.

    Returns:
        True si la venta se ejecutó correctamente, False si falló.
    """
    pnl = compute_pnl(trade, current_price)
    sold = False
    try:
        await sell_position(trade)
        sold = True
    except Exception as e:
        logger.error("Sell failed | trade=%s | reason=%s", trade.trade_id, e)

    if sold:
        try:
            record_result(TradeResult(
                trade_id=trade.trade_id,
                market_id=trade.market_id,
                result=result_enum.value,
                resolution_price=current_price,
                pnl_gross=pnl + trade.fees_paid,
                pnl_net=pnl,
                fees_total=trade.fees_paid,
                timestamp_resolution=datetime.now(timezone.utc),
            ))
        except Exception as rec_exc:
            logger.error("record_result failed | trade=%s | %s", trade.trade_id, rec_exc)
        await notify_fn(trade.market_id, pnl)
        logger.info(
            "Sell executed | trade=%s | result=%s | pnl=%.2f",
            trade.trade_id, result_enum.value, pnl,
        )

    if monitor_stop:
        monitor_stop()
    if shock_stop:
        shock_stop()

    return sold


def _make_take_profit_callback(trade, monitor_stop, shock_stop):
    """Retorna callback async que ejecuta take profit via _execute_sell_with_record."""
    async def _on_take_profit(t, current_price: float) -> None:
        await _execute_sell_with_record(
            t, current_price, TradeResultEnum.WIN,
            notify_fn=notify_take_profit,
            monitor_stop=monitor_stop,
            shock_stop=shock_stop,
        )
    return _on_take_profit


def _make_stop_loss_callback(trade, monitor_stop, shock_stop):
    """Retorna callback async que ejecuta stop loss con confirmación Telegram opcional.

    Modo AUTO: vende inmediatamente.
    Modo MANUAL (default): pide confirmación Telegram. Timeout → vende igual.
    """
    async def _on_stop_loss(t, current_price: float, pnl_unrealized: float) -> None:
        from bot.handlers.commands import get_agent_state
        auto_mode = get_agent_state().get("auto_sell", False)

        if not auto_mode:
            decision = await request_stop_loss_confirm(t.market_id, pnl_unrealized)
            if decision != SL_CONFIRMED:
                logger.info("Stop loss rejected by user | trade=%s", t.trade_id)
                return

        await _execute_sell_with_record(
            t, current_price, TradeResultEnum.LOSS,
            notify_fn=notify_stop_loss,
            monitor_stop=monitor_stop,
            shock_stop=shock_stop,
        )
    return _on_stop_loss


def _make_reanalysis_callback(trade):
    """Retorna callback async que notifica movimiento de precio (trigger 1: por precio)."""
    async def _on_reanalysis(t, current_price: float) -> None:
        price_move_pp = (current_price - t.entry_price) * 100
        await notify_reanalysis(t.market_id, price_move_pp)
        logger.info(
            "Reanalysis (price-move) triggered | trade=%s | price_move=%.1fpp",
            t.trade_id, price_move_pp,
        )
    return _on_reanalysis


def _make_periodic_reanalysis_callback(trade, market, monitor_stop=None, shock_stop=None):
    """Retorna callback async para re-análisis periódico (triggers 2 y 3).

    Corre News Analyst + Trader para re-estimar la probabilidad.
    Lógica de decisión post-resultado:
    - delta < REANALYSIS_DELTA_PP → solo notificar (sin acción)
    - delta >= REANALYSIS_DELTA_PP Y misma dirección → notificar + botones Vender/Conservar
    - delta >= REANALYSIS_DELTA_PP Y dirección invertida (tesis rota) → vender automáticamente
    """
    from phase2.reanalysis import run_reanalysis
    from config.constants import REANALYSIS_DELTA_PP

    async def _on_periodic_reanalysis(t, trigger_reason: str) -> None:
        logger.info(
            "Periodic reanalysis start | trade=%s | trigger=%s",
            t.trade_id[:8], trigger_reason,
        )
        try:
            result = await run_reanalysis(t, market, trigger_reason)
        except Exception as e:
            logger.error("Periodic reanalysis failed | trade=%s | %s", t.trade_id[:8], e)
            return

        await notify_reanalysis_result(
            market_id=t.market_id,
            old_prob=result.old_prob,
            new_prob=result.new_prob,
            delta_pp=result.delta_pp,
            new_action=result.new_signal.action,
            trigger_reason=trigger_reason,
        )

        if result.delta_pp < REANALYSIS_DELTA_PP:
            logger.info(
                "Reanalysis: delta %.1fpp < %.0fpp threshold — no action | trade=%s",
                result.delta_pp * 100, REANALYSIS_DELTA_PP * 100, t.trade_id[:8],
            )
            return

        # Detectar si la tesis se invirtió: el agente original compró YES pero ahora
        # el nuevo análisis dice NO (o viceversa) con delta significativo.
        original_action = t.action
        new_action = result.new_signal.action
        tesis_rota = (new_action != "WAIT" and new_action != original_action)

        if tesis_rota:
            logger.warning(
                "Reanalysis: tesis invertida %s→%s con delta=%.1fpp — vendiendo | trade=%s",
                original_action, new_action, result.delta_pp * 100, t.trade_id[:8],
            )
            current_price = market.current_price_yes if original_action == "YES" else (1 - market.current_price_yes)
            await _execute_sell_with_record(
                t, current_price, TradeResultEnum.LOSS,
                notify_fn=notify_stop_loss,
                monitor_stop=monitor_stop,
                shock_stop=shock_stop,
            )
        else:
            # Misma dirección pero prob cambió significativamente — pedir decisión al usuario
            logger.info(
                "Reanalysis: delta %.1fpp significativo, misma dirección — pidiendo confirmación | trade=%s",
                result.delta_pp * 100, t.trade_id[:8],
            )
            decision = await request_position_action(
                title="🔬 Re-análisis: cambio significativo",
                market_id=t.market_id,
                body_lines=[
                    f"Prob anterior: `{result.old_prob:.0%}` → Nueva: `{result.new_prob:.0%}` (`{result.delta_pp * 100:+.1f}pp`)",
                    f"Trigger: _{trigger_reason}_",
                    f"Nueva acción estimada: *{new_action}*",
                ],
                timeout_seconds=300,
                default_on_timeout=PA_HOLD,
            )
            if decision == PA_SELL:
                current_price = market.current_price_yes if original_action == "YES" else (1 - market.current_price_yes)
                await _execute_sell_with_record(
                    t, current_price, TradeResultEnum.LOSS,
                    notify_fn=notify_stop_loss,
                    monitor_stop=monitor_stop,
                    shock_stop=shock_stop,
                )

    return _on_periodic_reanalysis


def _make_spike_callback(trade, monitor_stop=None, shock_stop=None):
    """Retorna callback async para spike favorable.

    Lógica híbrida (literatura: Meister 2024, arXiv:2205.08913):
    - precio > MONITOR_SPIKE_AUTO_SELL_PRICE (0.85) → venta automática
      Kelly f*→0 cuando p→1, upside restante mínimo, no tiene sentido preguntar.
    - hours_remaining < MONITOR_SPIKE_AUTO_SELL_HOURS (24h) → venta automática
      Liquidez thin en últimas horas, timeout de confirmación es demasiado riesgo.
    - Caso intermedio → pide Vender/Conservar al usuario (timeout → conserva).
    """
    async def _on_spike(t, current_price: float, pct_gain: float, pnl: float) -> None:
        logger.info(
            "Spike alert | trade=%s | entry=%.3f | current=%.3f | gain=+%.0f%% | pnl=%.2f",
            t.trade_id[:8], t.entry_price, current_price, pct_gain * 100, pnl,
        )

        # Calcular horas restantes para decidir si venta automática
        hours_remaining = 999.0
        if t.resolution_date:
            delta = t.resolution_date - datetime.now(timezone.utc)
            hours_remaining = max(0.0, delta.total_seconds() / 3600)

        auto_sell = (
            current_price >= MONITOR_SPIKE_AUTO_SELL_PRICE
            or hours_remaining < MONITOR_SPIKE_AUTO_SELL_HOURS
        )

        if auto_sell:
            reason = (
                f"precio {current_price:.2f} ≥ {MONITOR_SPIKE_AUTO_SELL_PRICE}"
                if current_price >= MONITOR_SPIKE_AUTO_SELL_PRICE
                else f"solo {hours_remaining:.1f}h restantes"
            )
            logger.info("Spike: auto-sell | trade=%s | reason=%s", t.trade_id[:8], reason)
            await _execute_sell_with_record(
                t, current_price, TradeResultEnum.WIN,
                notify_fn=notify_take_profit,
                monitor_stop=monitor_stop,
                shock_stop=shock_stop,
            )
            return

        # Caso intermedio — pedir confirmación al usuario
        decision = await request_position_action(
            title="⚡ Spike de precio detectado",
            market_id=t.market_id,
            body_lines=[
                f"Entrada: `{t.entry_price:.2f}` → Actual: `{current_price:.2f}` (`+{pct_gain * 100:.0f}%`)",
                f"PnL realizable: `{pnl:+.2f} USDC`",
                "_El mercado puede estar incorporando información nueva_",
            ],
            timeout_seconds=300,
            default_on_timeout=PA_HOLD,
        )
        if decision == PA_SELL:
            logger.info("Spike: user chose SELL | trade=%s", t.trade_id[:8])
            await _execute_sell_with_record(
                t, current_price, TradeResultEnum.WIN,
                notify_fn=notify_take_profit,
                monitor_stop=monitor_stop,
                shock_stop=shock_stop,
            )
        else:
            logger.info("Spike: user chose HOLD (or timeout) | trade=%s", t.trade_id[:8])
    return _on_spike


def _make_adverse_drift_callback(trade, monitor_stop=None, shock_stop=None):
    """Retorna callback async para caída sostenida — pide Vender/Conservar al usuario.

    Timeout → conserva (requiere decisión explícita para vender en drift adverso).
    Si vende → ejecuta venta como LOSS via _execute_sell_with_record.
    """
    async def _on_adverse_drift(t, current_price: float, pct_drop: float, pnl: float) -> None:
        logger.info(
            "Adverse drift alert | trade=%s | current=%.3f | drop=%.0f%% | pnl=%.2f",
            t.trade_id[:8], current_price, pct_drop * 100, pnl,
        )
        decision = await request_position_action(
            title="📉 Caída sostenida detectada",
            market_id=t.market_id,
            body_lines=[
                f"Caída desde máximo reciente: `{pct_drop * 100:.0f}%`",
                f"Precio actual: `{current_price:.2f}` | PnL: `{pnl:+.2f} USDC`",
                "_El mercado puede estar descontando información no disponible en noticias_",
            ],
            timeout_seconds=300,
            default_on_timeout=PA_HOLD,
        )
        if decision == PA_SELL:
            logger.info("Adverse drift: user chose SELL | trade=%s", t.trade_id[:8])
            await _execute_sell_with_record(
                t, current_price, TradeResultEnum.LOSS,
                notify_fn=notify_stop_loss,
                monitor_stop=monitor_stop,
                shock_stop=shock_stop,
            )
        else:
            logger.info("Adverse drift: user chose HOLD (or timeout) | trade=%s", t.trade_id[:8])
    return _on_adverse_drift


async def run_pipeline(
    portfolio_usdc: float,
    fee_rate: float,
    multipliers: RegimeMultipliers | None = None,
) -> None:
    """Loop principal del pipeline — coordina ciclos continuos.

    Fase 0 escanea mercados cada SCANNER_INTERVAL_SECONDS.
    Fase 1→2→3 procesa candidatos de la cola uno por uno.
    Respeta el estado del bot (paused, sleeping, killed).

    Args:
        portfolio_usdc: Capital total disponible.
        fee_rate:       Tasa de fee del mercado.
        multipliers:    Multiplicadores Kelly (usa defaults si None).
    """
    if multipliers is None:
        multipliers = RegimeMultipliers()

    init_sqlite()
    init_duckdb()
    reset_stale_processing()

    logger.info("Pipeline started | portfolio=%.2f USDC", portfolio_usdc)

    # Relanzar monitors para trades abiertos de sesiones anteriores
    await _launch_recovery_monitors(portfolio_usdc)

    from bot.handlers.commands import get_agent_state, _agent_state

    # Pipeline arranca siempre en running=True.
    # Si Telegram está configurado, notifica al usuario — el control posterior
    # es vía /pause, /resume, /kill desde Telegram.
    _agent_state["running"] = True
    if settings.telegram_bot_token:
        try:
            from bot.notifications import _send
            await _send(
                "🟢 *TradingAgent iniciado*\n"
                f"Portfolio: `{portfolio_usdc:.2f} USDC`\n"
                "Usa /pause, /resume o /kill para controlar el pipeline."
            )
        except Exception as e:
            logger.warning("No se pudo enviar notificación de arranque: %s", e)
    else:
        logger.info("Telegram no configurado — pipeline en modo standalone")

    last_scan_at: float = 0.0
    _scan_cursor: str = "MA=="  # avanza página a página — reinicia al llegar a "LTE="

    while True:
        state = get_agent_state()

        if not state["running"]:
            logger.info("Pipeline stopped by kill switch")
            break

        if state["paused"] or state["sleeping"]:
            logger.debug("Pipeline paused/sleeping — waiting")
            await asyncio.sleep(30)
            continue

        # --- Fase 0: re-escanear si pasó el intervalo ---
        now = asyncio.get_event_loop().time()
        if now - last_scan_at >= SCANNER_INTERVAL_SECONDS:
            try:
                _, _scan_cursor = await run_scan(_scan_cursor)
                # Si llegamos al final del catálogo, reiniciar desde el principio
                if _scan_cursor == "LTE=":
                    logger.info("Scanner cursor reset — catálogo completo recorrido, reiniciando desde MA==")
                    _scan_cursor = "MA=="
                last_scan_at = asyncio.get_event_loop().time()
            except Exception as e:
                logger.error("Scanner failed: %s", e)

        # --- Fase 1→2→3: procesar siguiente candidato de la cola ---
        candidate = pop_next()
        if candidate is None:
            logger.debug("Queue empty — waiting for next scan")
            await asyncio.sleep(30)
            continue

        # Guardia de posición abierta — no comprar doble el mismo contrato
        if _has_open_position(candidate.market_id):
            logger.info(
                "Skipping market=%s — posición abierta sin resolver todavía",
                candidate.market_id,
            )
            mark_done(candidate.market_id)
            continue

        # Re-validar días a resolución — el candidato puede llevar horas/días en la cola
        # y lo que tenía 9 días al escanear puede tener 1 día al procesar (caso eaglet).
        real_resolution_date = candidate.scanned_at + timedelta(days=candidate.days_to_resolution)
        real_days_remaining = (real_resolution_date - datetime.now(timezone.utc)).total_seconds() / 86400
        if real_days_remaining < SCANNER_MIN_DAYS:
            logger.info(
                "Queue stale — market=%s | days_remaining=%.1f < %.1f — skipping",
                candidate.market_id, real_days_remaining, SCANNER_MIN_DAYS,
            )
            mark_done(candidate.market_id)
            continue

        market = _build_market_from_candidate(candidate, real_resolution_date)
        current_exposure = _get_current_exposure_usdc()

        # Kill switch: no más de MAX_TRADES_PER_DAY trades ejecutados hoy
        if _get_trades_today() >= MAX_TRADES_PER_DAY:
            logger.warning("Max trades per day (%d) reached — switching to monitor mode", MAX_TRADES_PER_DAY)
            await _monitor_until_midnight()
            # TODO (producción): reemplazar las dos líneas anteriores por:
            # await asyncio.sleep(60)
            # continue
            # → así el pipeline sigue escaneando y encolando para el día siguiente
            continue

        # Circuit breaker: pérdidas realizadas del día vs bankroll
        cb_loss, cb_limit = _daily_realized_loss_exceeds_limit(portfolio_usdc)
        if cb_loss is not None:
            logger.critical("CIRCUIT BREAKER — daily realized loss exceeds limit — pausing until midnight")
            await notify_circuit_breaker(cb_loss, cb_limit)
            await _monitor_until_midnight()
            continue

        # Leer balance real antes de cada ciclo — interés compuesto Kelly
        try:
            live_portfolio_usdc = await get_balance()
            logger.info("Live balance: %.2f USDC", live_portfolio_usdc)
        except Exception as e:
            logger.warning("Could not fetch live balance (%s) — using settings fallback %.2f USDC", e, portfolio_usdc)
            live_portfolio_usdc = portfolio_usdc

        # Guard de balance mínimo — evita gastar tokens LLM en Fase 1 si no hay
        # saldo suficiente para ejecutar el trade mínimo (Polymarket rechazaría on-chain).
        if live_portfolio_usdc < MIN_TRADE_SIZE_USDC:
            logger.info(
                "Balance %.2f USDC < MIN_TRADE_SIZE_USDC %.2f — skipping Fase 1, solo monitoreo activo",
                live_portfolio_usdc, MIN_TRADE_SIZE_USDC,
            )
            mark_done(candidate.market_id)
            await asyncio.sleep(60)
            continue

        # Guard de staleness — refrescar precio antes de gastar tokens LLM en Fase 1.
        # El candidato puede llevar horas en cola; si el precio ya se movió >10pp
        # el análisis previo ya no es válido y se descarta.
        try:
            fresh_book = await get_clob_price(candidate.market_id)
            fresh_price = fresh_book.best_bid  # mismo lado que yes_price en el scanner
            scanned_price = candidate.yes_price
            price_move = abs(fresh_price - scanned_price)
            if price_move > STALENESS_MAX_PRICE_MOVE:
                logger.info(
                    "Stale candidate — market=%s | scanned=%.3f fresh=%.3f move=%.3f > %.2f — skipping",
                    candidate.market_id, scanned_price, fresh_price, price_move, STALENESS_MAX_PRICE_MOVE,
                )
                mark_done(candidate.market_id)
                continue
        except Exception as e:
            logger.warning("Staleness check failed for market=%s (%s) — proceeding anyway", candidate.market_id, e)

        try:
            await run_cycle(
                market=market,
                portfolio_usdc=live_portfolio_usdc,
                fee_rate=fee_rate,
                multipliers=multipliers,
                current_exposure_usdc=current_exposure,
            )
            mark_done(candidate.market_id)
        except CircuitBreakerError:
            logger.critical("Circuit breaker — pipeline halted")
            mark_failed(candidate.market_id)
            return
        except Exception as e:
            logger.error("Cycle failed for market=%s: %s", candidate.market_id, e)
            mark_failed(candidate.market_id)


def _build_recovery_market(trade: "Trade", resolution_date: datetime | None) -> Market:
    """Construye un Market mínimo desde un Trade de recovery para re-análisis.

    Los campos de liquidez/volumen no están disponibles en recovery — se usan
    valores neutros. Solo market_id, question y resolution_date son relevantes
    para run_reanalysis (News Analyst + Trader).

    Trades legacy (anteriores a v0.4.8) tienen market_question vacío — en ese
    caso el re-análisis periódico no dispara (run_reanalysis lo detecta y retorna
    sin acción al no tener pregunta con la que construir el prompt del agente).
    """
    return Market(
        market_id=trade.market_id,
        no_token_id=trade.condition_id or "",
        question=trade.market_question or "",
        category="",
        resolution_date=resolution_date,
        current_price_yes=trade.entry_price,
        volume_24h_usdc=0.0,
        volume_7d_usdc=0.0,
        spread=0.0,
        tags=[],
    )


def _build_market_from_candidate(candidate: MarketCandidate, resolution_date: datetime | None = None) -> Market:
    """Construye un objeto Market desde un MarketCandidate de Fase 0.

    resolution_date: fecha absoluta calculada por el caller (scanned_at + days_to_resolution).
    Si no se pasa, se reconstruye desde days_to_resolution (menos preciso — solo para compatibilidad).
    """
    if resolution_date is None:
        resolution_date = candidate.scanned_at + timedelta(days=candidate.days_to_resolution)
    return Market(
        market_id=candidate.market_id,
        no_token_id=candidate.no_token_id,
        question=candidate.question,
        category="",
        resolution_date=resolution_date,
        current_price_yes=candidate.yes_price,
        volume_24h_usdc=candidate.volume_24h,
        volume_7d_usdc=candidate.volume_24h * 7,  # estimación conservadora
        spread=candidate.spread,
        tags=candidate.tags,
    )


def _get_current_exposure_usdc() -> float:
    """Suma el sizing de todos los trades ejecutados sin resultado aún."""
    with get_db() as conn:
        row = conn.execute("""
            SELECT COALESCE(SUM(t.sizing_usdc), 0.0) as total
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
        """).fetchone()
    return float(row["total"])


def _has_open_position(market_id: str) -> bool:
    """Retorna True si ya hay un trade EXECUTED para este mercado sin resultado aún.

    Usa condition_id (token_id_YES) como identificador del mercado como evento —
    independiente de si el trade fue YES (market_id=token_YES) o NO (market_id=token_NO).
    Fallback a market_id para trades legacy sin condition_id.
    """
    with get_db() as conn:
        row = conn.execute("""
            SELECT COUNT(*) as n
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE (
                    (t.condition_id != '' AND t.condition_id = ?)
                 OR (t.condition_id  = '' AND t.market_id   = ?)
                )
              AND t.status = 'EXECUTED'
              AND r.trade_id IS NULL
        """, (market_id, market_id)).fetchone()
    return int(row["n"]) > 0


def _get_trades_today() -> int:
    """Cuenta los trades ejecutados hoy (UTC) — kill switch diario."""
    with get_db() as conn:
        row = conn.execute("""
            SELECT COUNT(*) as total
            FROM trades
            WHERE status = 'EXECUTED'
              AND date(timestamp_entry) = date('now')
        """).fetchone()
    return int(row["total"])


def _get_open_trades() -> list[dict]:
    """Retorna trades EXECUTED sin resultado registrado (posiciones abiertas)."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT t.trade_id, t.market_id, t.action, t.entry_price,
                   t.sizing_usdc, t.estimated_probability,
                   t.domain, t.condition_id, t.resolution_date, t.market_question
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED'
              AND r.trade_id IS NULL
        """).fetchall()
    return [dict(r) for r in rows]


async def _launch_recovery_monitors(portfolio_usdc: float) -> None:
    """Relanza PositionMonitor + ShockGuard para trades abiertos de sesiones anteriores.

    Se llama al arrancar el pipeline. Garantiza que posiciones abiertas en DB
    siempre tienen un monitor activo, incluso tras reinicios del servicio.
    """
    from core.models.trade import Trade
    from core.enums import ExecutionStatus

    open_trades = _get_open_trades()
    if not open_trades:
        logger.info("Recovery monitors | no open positions found")
        return

    logger.info("Recovery monitors | launching for %d open trade(s)", len(open_trades))
    for t in open_trades:
        # Parsear resolution_date — guardada como TEXT ISO en DB, Trade espera datetime | None
        raw_resolution = t.get("resolution_date")
        resolution_dt = None
        if raw_resolution:
            try:
                resolution_dt = datetime.fromisoformat(raw_resolution).replace(tzinfo=timezone.utc) \
                    if raw_resolution.endswith("Z") is False \
                    else datetime.fromisoformat(raw_resolution.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                logger.warning("Recovery: could not parse resolution_date='%s' for trade=%s", raw_resolution, t["trade_id"])

        trade = Trade(
            trade_id=t["trade_id"],
            cycle_id="recovery",
            market_id=t["market_id"],
            condition_id=t.get("condition_id") or "",
            action=t["action"],
            order_type="LIMIT_GTD",
            entry_price=t["entry_price"],
            sizing_usdc=t["sizing_usdc"],
            kelly_f=0.0,
            fees_paid=0.0,
            status=ExecutionStatus.EXECUTED.value,
            estimated_probability=t.get("estimated_probability"),
            domain=t.get("domain") or "default",
            resolution_date=resolution_dt,
            market_question=t.get("market_question") or "",
        )
        # Reconstruir Market mínimo para re-análisis en recovery
        # market_question guardado en Trade desde v0.4.8 — trades legacy tendrán string vacío
        recovery_market = _build_recovery_market(trade, resolution_dt)

        shock_guard = ShockGuard(trade)
        monitor = PositionMonitor(
            trade,
            portfolio_usdc,
            on_reanalysis=_make_reanalysis_callback(trade),
        )
        monitor._on_take_profit = _make_take_profit_callback(trade, monitor.stop, shock_guard.stop)
        monitor._on_stop_loss = _make_stop_loss_callback(trade, monitor.stop, shock_guard.stop)
        monitor._on_spike = _make_spike_callback(trade, monitor.stop, shock_guard.stop)
        monitor._on_adverse_drift = _make_adverse_drift_callback(trade, monitor.stop, shock_guard.stop)
        monitor._on_periodic_reanalysis = _make_periodic_reanalysis_callback(trade, recovery_market, monitor.stop, shock_guard.stop)
        asyncio.create_task(shock_guard.run(), name=f"shock_{trade.trade_id[:8]}")
        asyncio.create_task(monitor.run(), name=f"monitor_{trade.trade_id[:8]}")
        logger.info(
            "Recovery monitor launched | trade=%s | market=%s | action=%s | entry=%.4f",
            trade.trade_id[:12], trade.market_id[:12], trade.action, trade.entry_price,
        )


def _daily_realized_loss_exceeds_limit(portfolio_usdc: float) -> tuple[float, float] | tuple[None, None]:
    """Retorna (daily_loss, limit) si las pérdidas realizadas hoy superan MAX_DAILY_LOSS_PCT,
    o (None, None) si no se ha superado el límite.

    Solo cuenta trades cerrados con pnl_net negativo — no PnL no realizado.
    Solo cuenta trades cuyo cycle_id no es ORPHAN_RECOVERED (ventas manuales de limpieza).
    """
    with get_db() as conn:
        row = conn.execute("""
            SELECT COALESCE(SUM(r.pnl_net), 0.0) as total_loss
            FROM trade_results r
            JOIN trades t ON r.trade_id = t.trade_id
            WHERE r.pnl_net < 0
              AND t.cycle_id != 'ORPHAN_RECOVERED'
              AND date(r.timestamp_resolution) = date('now')
        """).fetchone()
    daily_loss = abs(float(row["total_loss"]))
    limit = portfolio_usdc * MAX_DAILY_LOSS_PCT
    if daily_loss >= limit:
        logger.critical(
            "CIRCUIT BREAKER check | daily_realized_loss=%.2f >= limit=%.2f (%.0f%% of %.2f)",
            daily_loss, limit, MAX_DAILY_LOSS_PCT * 100, portfolio_usdc,
        )
        return daily_loss, limit
    return None, None


async def _monitor_until_midnight() -> None:
    """Espera hasta medianoche UTC para reanudar ejecución de nuevos trades.

    Los PositionMonitor corren en background (lanzados en run_cycle o recovery).
    Esta función solo bloquea el pipeline hasta el reset diario.
    """
    now = datetime.now(timezone.utc)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds_to_midnight = (midnight - now).total_seconds()

    logger.info(
        "Monitor mode active — %.0f min until midnight UTC reset",
        seconds_to_midnight / 60,
    )

    while True:
        now = datetime.now(timezone.utc)
        if now >= midnight:
            logger.info("Midnight UTC reached — resuming pipeline")
            return
        await asyncio.sleep(60)

