from enum import Enum


class MarketRegime(str, Enum):
    BULL = "BULL"
    LATERAL = "LATERAL"
    BEAR = "BEAR"


class Action(str, Enum):
    YES = "YES"
    NO = "NO"
    WAIT = "WAIT"


class OrderType(str, Enum):
    LIMIT_GTC = "LIMIT_GTC"
    LIMIT_GTD = "LIMIT_GTD"
    MARKET_FOK = "MARKET_FOK"


class TradeResult(str, Enum):
    WIN = "WIN"
    LOSS = "LOSS"
    VOID = "VOID"      # resolución inválida o cancelada
    PENDING = "PENDING"


class ExecutionStatus(str, Enum):
    EXECUTED = "EXECUTED"
    ABORTED = "ABORTED"
    PARTIAL = "PARTIAL"
