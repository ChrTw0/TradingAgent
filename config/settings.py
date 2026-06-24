from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración central del sistema. Valores servidos por .env"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- API Keys ---
    openrouter_api_key: str | None = None
    gemini_api_key: str | None = None
    gemini_api_key_secondary: str | None = None
    polymarket_private_key: str | None = None
    polymarket_api_key: str | None = None
    polymarket_api_secret: str | None = None
    polymarket_api_passphrase: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None

    # --- LLM Models ---
    llm_reasoning: str | None = None       # claude-sonnet-4-5 via openrouter
    llm_fast: str | None = None            # claude-haiku-4-5 via openrouter
    llm_reflection: str | None = None      # deepseek-chat via openrouter
    llm_base_url: str | None = None        # openrouter base url

    # --- Embeddings ---
    embedding_model: str | None = None     # nombre del modelo
    embedding_backend: str = "llama"       # "llama" | "hf"
    llama_server_url: str | None = None    # http://localhost:8080

    # --- Fase 0: Scanner ---
    scanner_mode: str = "volatility"       # "volatility" | "theta"

    # --- SearXNG ---
    searxng_url: str | None = None         # http://localhost:8080

    # --- Polymarket ---
    polymarket_funder: str | None = None       # Safe/proxy wallet address (Gnosis Safe de Polymarket UI)
    polymarket_clob_url: str | None = None
    polymarket_gamma_url: str | None = None
    polymarket_ws_url: str | None = None

    # --- CoinGecko ---
    coingecko_api_key: str | None = None   # opcional, free tier sin key

    # --- Domain Oracles ---
    football_data_api_key: str | None = None   # football-data.org free tier
    fred_api_key: str | None = None            # FRED (Federal Reserve) free
    balldontlie_api_key: str | None = None     # balldontlie.io NBA API (free tier requiere key)

    # --- Fase 2: Ejecución ---
    portfolio_usdc: float = 100.0              # capital total del portafolio en USDC
    polymarket_fee_rate: float = 0.02          # tasa de fee Polymarket (2% por defecto)

    # --- Bases de datos ---
    sqlite_path: str | None = None
    duckdb_path: str | None = None
    vector_db_path: str | None = None      # path para zvec o lancedb

    # --- Redis (opcional, producción) ---
    redis_url: str | None = None


# Instancia singleton — importar desde aquí en toda la app
settings = Settings()
