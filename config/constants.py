"""Umbrales, límites y parámetros fijos del sistema.

Estos valores NO cambian en runtime. Los ajustables por el usuario
van en settings.py (servidos por .env) o en la DB de config.
"""

# --- Fase 0: Scanner — Fuente CLOB ---
CLOB_SCAN_BATCH_SIZE = 20               # tokens por llamada a get_prices bulk
CLOB_SCAN_MAX_MARKETS = 5000            # máximo de sampling markets a procesar — cubre universo completo (~4000 activos)

# --- Fase 0: Scanner — Filtros duros ---
SCANNER_MIN_VOLUME_24H = 500            # USDC — volumen mínimo 24h
SCANNER_MIN_LIQUIDITY = 5_000           # USDC — liquidez mínima en order book
SCANNER_MAX_SPREAD = 0.05               # spread bid-ask máximo (CLOB real)
SCANNER_MIN_DAYS = 5.0                  # días mínimos a resolución
                                        # Literatura (PANews 290k markets): bajo 3 días liquidez colapsa,
                                        # bajo 5 días spread se ensancha y salida es casi imposible para small taker
SCANNER_MAX_DAYS = 21                   # días máximos a resolución
                                        # Capital efficiency: con ~20 USDC no conviene bloquear capital >3 semanas
                                        # 21 días captura deportes (1-2 semanas) y política (3-4 semanas)
                                        # sin llegar al mes completo de bloqueo de 30 días
SCANNER_TOP_N = 15                      # candidatos a pasar a Fase 1 por ciclo
SCANNER_INTERVAL_SECONDS = 600          # cada cuánto re-escanea Fase 0 (10 min)

# --- Fase 0: Scanner — Modo Volatilidad (A) ---
SCANNER_VOLATILITY_PRICE_LOW = 0.20     # precio mínimo para modo volatilidad
SCANNER_VOLATILITY_PRICE_HIGH = 0.80    # precio máximo para modo volatilidad

# --- Fase 0: Scanner — Modo Theta (B) ---
SCANNER_THETA_PRICE_LOW_MIN = 0.02      # rango bajo: mínimo
SCANNER_THETA_PRICE_LOW_MAX = 0.08      # rango bajo: máximo
SCANNER_THETA_PRICE_HIGH_MIN = 0.92     # rango alto: mínimo
SCANNER_THETA_PRICE_HIGH_MAX = 0.98     # rango alto: máximo

# --- Fase 1: Señal ---
MIN_CONFIDENCE = 0.55           # por debajo → ABORT automático
AUTO_EXECUTE_CONFIDENCE = 0.65  # por encima → ejecución sin aprobación humana
GREY_ZONE_LOW = 0.55            # zona gris: espera aprobación Telegram
GREY_ZONE_HIGH = 0.65
MIN_EDGE = 0.10                 # edge mínimo: prob_estimada - prob_mercado — bajado de 0.12 a 0.10 (v0.5.3: literatura exige 10pp mínimo después de fees+error de modelo; 0.12 excluía demasiado)
DEBATE_ROUNDS_DEFAULT = 2       # rondas de debate bull/bear

# --- Fase 1: Gatekeeper (short-circuit post-analistas) ---
GATEKEEPER_MIN_URGENCY = 0.10          # urgencia mínima para justificar debate
GATEKEEPER_MIN_EDGE_ESTIMATE = 0.07    # edge mínimo estimado para justificar debate — consistente con MIN_EDGE=0.10 (margen pre-análisis ligero)
GATEKEEPER_MAX_SPREAD = 0.15           # spread máximo ejecutable — por encima el mercado está congelado
GATEKEEPER_LIQUIDITY_KEYWORDS = [     # keywords que indican mercado intocable en market_analysis
    "untradeable", "non-tradable", "not tradable", "untradable",
    "frozen", "paralyzed", "paralysed", "broken", "non-existent",
    "spread is", "spread of 0.9", "spread of 1",
]

# --- Fase 1: News & Sentiment fetch ---
NEWS_MAX_SEARCH_RESULTS = 10           # resultados SearXNG por búsqueda
NEWS_MAX_SCRAPE_ARTICLES = 3           # artículos a scrapear full-text
NEWS_MAX_ARTICLE_CHARS = 2000          # chars máximo por artículo scrapeado
SENTIMENT_MAX_SEARCH_RESULTS = 10      # resultados SearXNG para sentimiento
TOOL_CALL_MAX_ROUNDS = 5               # rondas máximas de tool calling por agente

# --- Fase 1: Devil's Advocate condicional ---
DA_CONSENSUS_THRESHOLD = 0.15  # |bull_prob - bear_prob| < 0.15 → consenso sospechoso → invocar DA

# --- Fase 1: Régimen ---
REGIME_RETURN_WINDOW = 20               # días para calcular retorno de referencia
REGIME_VOLATILITY_WINDOW = 20           # días para calcular volatilidad
REGIME_REFERENCE_ASSET = "bitcoin"      # activo macro de referencia (CoinGecko ID)
REGIME_CRYPTO_KEYWORDS = [             # palabras clave para detectar mercados crypto
    "bitcoin", "btc", "ethereum", "eth", "solana", "sol", "crypto",
    "blockchain", "defi", "nft", "altcoin", "coinbase", "binance",
]
REGIME_BULL_RETURN_THRESHOLD = 0.05     # retorno 20d > 5%  → BULL
REGIME_BEAR_RETURN_THRESHOLD = -0.05    # retorno 20d < -5% → BEAR
REGIME_HIGH_VOL_THRESHOLD = 0.04        # volatilidad diaria > 4% → penalizar sizing
KELLY_MULTIPLIER_BULL = 1.00
KELLY_MULTIPLIER_LATERAL = 0.75
KELLY_MULTIPLIER_BEAR = 0.40

# --- Domain Router ---
DOMAIN_SPORTS_KEYWORDS = [
    # Excluir palabras genéricas como "win", "beat", "game" — demasiado ambiguas
    "match", "championship", "league cup", "world cup", "grand slam",
    "nba", "nfl", "nhl", "mlb", "ufc", "mma", "tennis", "f1", "formula 1",
    "soccer", "football club", "basketball", "baseball", "hockey",
    "premier league", "champions league", "la liga", "serie a", "bundesliga",
    # College / other sports
    "ncaa", "march madness", "college basketball", "college football",
    "nhl", "stanley cup", "playoffs",
]
DOMAIN_MACRO_KEYWORDS = [
    "inflation", "cpi", "fed", "federal reserve", "interest rate", "gdp",
    "unemployment", "recession", "rate hike", "rate cut", "fomc",
    "treasury", "yield", "bond",
]
DOMAIN_SPORTS_TAGS = [
    "Sports", "Soccer", "Football", "Basketball", "Tennis", "Baseball",
    "Hockey", "F1", "UFC", "MMA",
    # College sports
    "NCAA", "NCAA Basketball", "NCAA Football", "March Madness", "College Sports",
    # Other
    "NHL", "Golf", "Olympics", "Rugby", "Cricket",
    # Extended — tags reales observados en Polymarket API
    "NBA", "NBA Finals", "NBA Champion", "Stanley Cup", "Champions League",
    "Europa League", "UEFA Europa League", "FIFA World Cup", "2026 FIFA World Cup",
    "world cup", "Esports",
]
DOMAIN_MACRO_TAGS = ["Economics", "Macro", "Finance", "Fed", "Inflation", "Crypto"]
DOMAIN_POLITICS_TAGS = [
    # Tags exactos observados en Polymarket CLOB API (sampling-markets)
    "Politics", "Elections", "Global Elections", "World Elections",
    "US Election", "Geopolitics", "Macro Geopolitics",
    "Governor midterms", "Governor Primary", "primary elections",
    "Trade War", "Mexico Cartel War",
]
DOMAIN_POLITICS_KEYWORDS = [
    # Fallback por pregunta cuando no hay tag político explícito
    "president", "congress", "senate", "election", "govern", "geopolit",
    "ceasefire", "treaty", "diplomat", "sanction", "minister", "parliament",
]

# --- Football-data.org ---
FOOTBALL_DATA_BASE_URL = "https://api.football-data.org/v4"
FOOTBALL_DATA_H2H_LIMIT = 5      # últimos N partidos H2H a inyectar

# --- BallDontLie (NBA) ---
BALLDONTLIE_BASE_URL = "https://api.balldontlie.io/v1"
NBA_RECENT_GAMES_LIMIT = 5       # últimos N partidos de forma reciente a inyectar

# --- FRED API ---
FRED_BASE_URL = "https://api.stlouisfed.org/fred"
FRED_SERIES_CPI = "CPIAUCSL"         # CPI All Urban Consumers
FRED_SERIES_FED_FUNDS = "FEDFUNDS"   # Fed Funds Rate
FRED_SERIES_UNEMPLOYMENT = "UNRATE"  # Unemployment Rate
FRED_OBSERVATION_LIMIT = 6           # últimas N observaciones a inyectar

# --- Polymarket ---
POLYMARKET_CHAIN_ID = 137       # Polygon mainnet

# --- Fase 2: Pre-trade validation ---
MIN_LIQUIDITY_USDC = 10_000     # liquidez mínima en order book
MAX_SPREAD_PCT = 0.05           # spread bid-ask máximo (5%)
MAX_FEE_RATIO = 0.30            # fees / profit bruto máximo (30%)
MIN_TRADE_SIZE_USDC = 3.0       # sizing mínimo en USDC — Polymarket mínimo real = 5 contratos (no USDC)
MIN_TOKEN_PRICE = 0.10          # precio mínimo del token — Bürgi et al. (2025): tokens <10¢ pierden >60% en promedio
MAX_POSITION_PCT = 0.20         # máximo 20% del portafolio por trade — TEMPORAL para portfolio <50 USDC
                                # TODO: reducir a 0.10 cuando portfolio supere ~50 USDC
MAX_POSITION_USDC = 3.0         # cap absoluto por trade en USDC (fase de prueba con ~13 USDC)
MAX_TRADES_PER_DAY = 6          # máximo trades por día
MAX_DAILY_LOSS_PCT = 1.0        # TODO (producción): bajar a 0.05 (5%) — desactivado temporalmente en entorno de pruebas
STALENESS_MAX_PRICE_MOVE = 0.10 # máximo movimiento de precio entre scan y ejecución (10pp) — si movió más, el análisis ya no es válido

# --- LLM Retry ---
LLM_REQUEST_TIMEOUT = 300             # timeout por llamada individual (5 min) — LiteLLM default es 600s
LLM_MAX_RETRIES = 5                   # intentos máximos por vuelta de key pool
LLM_RETRY_BASE_DELAY = 2.0           # delay inicial en segundos
LLM_RETRY_BACKOFF_FACTOR = 2.0       # multiplicador exponencial
LLM_RETRY_MAX_DELAY = 60.0           # delay máximo entre reintentos
LLM_JSON_MAX_RETRIES = 3             # reintentos por respuesta JSON/schema inválida
LLM_503_MAX_ROUNDS = 4               # vueltas completas del pool ante 503 (4 × 5 = 20 intentos máx)
LLM_503_ROUND_DELAY = 15.0           # espera entre vueltas completas del pool ante 503

# --- Time Decay ---
URGENCY_HIGH_DAYS = 3              # contratos <= 3 días → urgencia máxima (1.0)
URGENCY_LOW_DAYS = 30              # contratos >= 30 días → urgencia mínima (0.0)
CAPITAL_LOCK_URGENCY_THRESHOLD = 0.30  # urgencia < 0.30 → penalizar Kelly
CAPITAL_LOCK_PENALTY_MULTIPLIER = 0.60 # multiplicador Kelly por capital inmovilizado

# --- Fase 2: Kelly ---
KELLY_CONFIDENCE_THRESHOLD = 0.60  # por debajo → Kelly × 0.50
KELLY_CONFIDENCE_HALF_MULTIPLIER = 0.50
KELLY_URGENCY_THRESHOLD = 0.30     # por debajo → Kelly × 0.60
KELLY_URGENCY_MULTIPLIER = 0.60

# --- Fase 2: Executor — selección de tipo de orden ---
EXECUTOR_FOK_URGENCY_THRESHOLD = 0.90   # urgencia mínima para considerar FOK
EXECUTOR_FOK_MIN_ASK_DEPTH_USDC = 10.0  # profundidad ask mínima para usar FOK (USDC)
                                         # Si no hay suficiente depth → GTD aunque urgencia sea alta

# --- Fase 2: Shock Guard ---
SHOCK_PRICE_DROP_PCT = 0.15     # caída de precio en < 60s → emergencia
SHOCK_SPREAD_PCT = 0.20         # spread > 20% → colapso de liquidez
SHOCK_WINDOW_SECONDS = 60

# --- Fase 2: Ecuaciones matemáticas de posición ---
# Meister (2024) arXiv:2412.14144 — Kelly para contratos binarios [0,1]
KELLY_EDGE_DECAY_THRESHOLD = 0.30   # f*_now / f*_entry < 30% → edge agotado → EXIT

# Le (2026) arXiv:2602.19520 — θ̂ por dominio × bin temporal (Tabla 3)
# Bins en HORAS — unidad explícita para evitar errores de conversión
THETA_HAT = {
    "Politics":  {"0-1h": 1.34, "1-24h": 1.52, "1d-7d": 1.83, "7d+": 1.73},
    "Sports":    {"0-1h": 1.10, "1-24h": 1.05, "1d-7d": 1.04, "7d+": 1.74},
    "Crypto":    {"0-1h": 0.99, "1-24h": 1.01, "1d-7d": 1.12, "7d+": 1.36},
    "Finance":   {"0-1h": 0.96, "1-24h": 0.98, "1d-7d": 1.07, "7d+": 1.20},
    "default":   {"0-1h": 0.99, "1-24h": 1.10, "1d-7d": 1.32, "7d+": 1.32},
}

# Dalen (2025) arXiv:2510.15205 — umbral boundary
# S'(x) = p*(1-p) < threshold → régimen jump-dominated (solo eventos discretos mueven precio)
# Equivale a p < ~10% (0.10 * 0.90 = 0.09)
BOUNDARY_VOL_THRESHOLD = 0.09

# Maresca (2026) arXiv:2602.21091 — costo de oportunidad
# T debe estar en AÑOS: hours / 8760  (365*24)
RISK_FREE_RATE_ANNUAL = 0.05        # tasa libre de riesgo anual (5%)

# Filtros de entrada — validator.py
MIN_EXPECTED_PROFIT_USDC = 0.50     # profit mínimo al kelly exit (Meister 2024)
LONGSHOT_MIN_CONFIDENCE = 0.85      # confianza mínima en boundary + tiempo crítico (Bürgi 2025)
LONGSHOT_CRITICAL_HOURS = 168.0     # 7 días en horas — ventana crítica para longshots

# --- Fase 2: Re-análisis periódico activo ---
# Trigger 1: movimiento de precio (ya existe MONITOR_REANALYSIS_PRICE_MOVE)
# Trigger 2: boundary + adverse drift (combinación señal/régimen)
# Trigger 3: fallback adaptativo — intervalo escala con hours_remaining (Le 2026 + Hsieh 2018)
#   Cuanto más cerca de resolución, más frecuente. Ventanas alineadas con bins de θ̂ de Le.
REANALYSIS_DELTA_PP = 0.15              # cambio mínimo en estimated_prob para actuar (15pp)
REANALYSIS_FALLBACK_7D_TICKS  = 1440   # >168h restantes → re-análisis cada 24h (poll=60s)
REANALYSIS_FALLBACK_1D_TICKS  = 720    # 24-168h restantes → cada 12h
REANALYSIS_FALLBACK_24H_TICKS = 240    # 1-24h restantes → cada 4h
REANALYSIS_FALLBACK_1H_TICKS  = 20     # <1h restante → cada 20min

# --- Fase 2: Monitor — salida anticipada ---
MONITOR_TAKE_PROFIT_PCT = 0.60      # fallback legacy: cerrar cuando PnL ≥ 60% del máximo teórico
MONITOR_KELLY_EXIT_MARGIN = 0.05    # Kelly exit: vender cuando precio >= q_estimada - 0.05 (edge agotado)
                                    # Ej: compré YES a 0.70 → max teórico = 0.30 USDC/contrato
                                    #     take profit en 0.30 * 0.60 = 0.18 USDC/contrato
MONITOR_STOP_LOSS_PCT = 0.40        # cerrar posición cuando pérdida ≥ 40% del sizing
                                    # Ej: sizing = 5 USDC → stop loss en -2 USDC
MONITOR_REANALYSIS_PRICE_MOVE = 0.20  # re-analizar con Fase 1 si precio mueve ≥ 20pp
                                      # Sung et al. 2019: ≥ 20pp es señal vs ruido
EXECUTOR_FOK_RESIDUAL_THRESHOLD = 0.1   # contratos residuales tras FOK que justifican retry GTD
MONITOR_SPREAD_GUARD = 0.10         # spread máximo para decisiones de exit — Polymarket usa este umbral
                                    # por encima: libro vacío o roto → mid_price no es fiable → skip exit logic
MONITOR_CONFIRMATION_TICKS = 2      # ticks consecutivos requeridos para disparar stop loss / hold_or_exit EXIT
                                    # con poll=60s → 2 minutos de señal sostenida antes de actuar
MONITOR_SPIKE_PCT = 0.30            # alerta de spike: precio subió ≥ 30% desde entry en dirección favorable
                                    # Ej: compré NO a 0.40 → spike si precio NO sube a ≥ 0.52
MONITOR_SPIKE_COOLDOWN_TICKS = 30   # ticks mínimos entre alertas de spike (~30 min con poll=60s)
                                    # previene false triggers por bid momentáneo ruidoso
MONITOR_SPIKE_AUTO_SELL_PRICE = 0.85  # precio ≥ 0.85 → venta automática sin confirmación del usuario
                                      # Literatura: Kelly f*→0 cuando p→1, upside restante mínimo
                                      # (Meister 2024, arXiv:2205.08913 convergencia near resolution)
MONITOR_SPIKE_AUTO_SELL_HOURS = 24.0  # horas restantes < 24 → venta automática sin confirmación
                                      # Liquidez thin en últimas horas, salir tarde es costoso
MONITOR_ADVERSE_DRIFT_PCT = 0.20    # caída ≥ 20% desde el máximo de la ventana → alerta de salida
                                    # Kyle (1985): informed sellers liquidan gradualmente — caída sostenida
                                    # es la firma de que el mercado sabe algo que el News Analyst no encontró
MONITOR_ADVERSE_DRIFT_WINDOW_TICKS = 240  # ventana rolling de 240 ticks (~4h con poll=60s) para calcular máximo reciente
MONITOR_ADVERSE_DRIFT_COOLDOWN_TICKS = 60  # ticks mínimos entre alertas de adverse drift (~1h)

# --- Fase 2: Orden limit ---
LIMIT_ORDER_TIMEOUT_MINUTES = 5   # tiempo antes de ajustar precio
LIMIT_ORDER_EXPIRY_SECONDS = 300  # orden GTD expira a los 5min — margen para llenado + threshold Polymarket
EXECUTOR_FILL_POLL_INTERVAL = 20  # segundos entre cada consulta de fill tras colocar orden
EXECUTOR_FILL_MAX_RETRIES = 18    # reintentos de verificación de fill (18 × 20s = 360s ≥ GTD 300s)

# --- Fase 3: Memoria Live-Evo ---
ALPHA = 0.15                    # tasa de refuerzo al ganar
BETA = 0.20                     # tasa de decaimiento al perder
PURGE_WEIGHT_THRESHOLD = 0.10   # peso mínimo antes de purgar heurística
PURGE_MIN_APPLICATIONS = 5      # aplicaciones mínimas antes de purgar

# --- Fase 3: Calibración ---
CALIBRATION_WINDOW = 50         # trades para histograma Brier Score
REFLECTION_TRIGGER = 10         # trades resueltos → ejecutar Agente Reflexión
CALIBRATION_BUCKETS = [
    (0.50, 0.60),
    (0.60, 0.70),
    (0.70, 0.80),
    (0.80, 0.90),
    (0.90, 1.00),
]

# --- Fase 3: RAG context ---
TOP_EXPERIENCES = 5                             # experiencias similares inyectadas en Fase 1
TOP_GUIDELINES = 3                              # meta-guidelines activas inyectadas en Fase 1
COLLECTION_EXPERIENCES = "experience_bank"      # nombre colección vector store
COLLECTION_GUIDELINES = "guideline_bank"        # nombre colección vector store

# --- Bot Telegram ---
APPROVAL_TIMEOUT_MINUTES = 10       # sin respuesta en zona gris → ABORT automático
BOT_MAX_MESSAGE_LENGTH = 4096       # límite de Telegram por mensaje
BOT_REPORT_TRUNCATE_LENGTH = 3000   # truncar reportes largos antes de enviar
BOT_PARSE_MODE = "Markdown"         # formato de mensajes Telegram
