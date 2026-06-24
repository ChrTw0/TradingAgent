# Importación lazy — importar directamente desde los módulos
# Ej: from phase2.sizing import compute_sizing

__all__ = [
    "validate",
    "compute_sizing", "SizingResult",
    "record_trade", "record_result", "build_trade_id",
    "execute", "abort",
    "ShockGuard",
    "PositionMonitor",
]
