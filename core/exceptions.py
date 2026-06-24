"""Excepciones del dominio TradingAgent."""


class TradingAgentError(Exception):
    """Base para todas las excepciones del dominio."""


# --- LLM ---

class LLMError(TradingAgentError):
    """Error base de llamadas LLM."""


class LLMRateLimitError(LLMError):
    """429 — rate limit alcanzado en todas las keys disponibles."""


class LLMResponseFormatError(LLMError):
    """La respuesta del LLM no cumple el formato JSON/schema esperado."""


class LLMAllKeysExhaustedError(LLMError):
    """Todas las API keys disponibles están saturadas (429)."""


# --- Fase 1 ---

class SignalGenerationError(TradingAgentError):
    """Error durante la generación de señal en Fase 1."""


class MarketDataUnavailableError(TradingAgentError):
    """No se pudo obtener datos del mercado desde Polymarket."""


class RegimeDetectionError(TradingAgentError):
    """Error al detectar el régimen de mercado."""


# --- Fase 2 ---

class PreTradeValidationError(TradingAgentError):
    """Una o más validaciones pre-trade fallaron."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"Pre-trade validation failed: {reason}")


class InsufficientEdgeError(PreTradeValidationError):
    """Edge calculado no supera el umbral mínimo requerido."""


class InsufficientLiquidityError(PreTradeValidationError):
    """Liquidez del order book por debajo del mínimo requerido."""


class SpreadTooWideError(PreTradeValidationError):
    """Spread bid-ask supera el umbral máximo permitido."""


class FeesTooHighError(PreTradeValidationError):
    """Fees esperados superan el 30% del profit estimado."""


class SizingBelowMinimumError(PreTradeValidationError):
    """Sizing calculado está por debajo del mínimo rentable."""


class ExecutionError(TradingAgentError):
    """Error durante la ejecución de la orden en el mercado."""


class ShockGuardActivatedError(TradingAgentError):
    """Shock Guard activó cierre de emergencia de la posición."""


class CircuitBreakerError(TradingAgentError):
    """Circuit Breaker activado: pérdida diaria superó el límite."""


# --- Fase 3 ---

class MemoryBankError(TradingAgentError):
    """Error al leer/escribir en Experience Bank o Meta-Guideline Bank."""


class EvaluationError(TradingAgentError):
    """Error durante el cálculo de métricas post-trade."""
