"""Configuración global de pytest para TradingAgent."""
import os
import pytest

# Forzar variables de entorno mínimas para que settings no falle en tests
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "0000000000:test-token")
os.environ.setdefault("TELEGRAM_CHAT_ID", "123456789")
os.environ.setdefault("SQLITE_PATH", ":memory:")
os.environ.setdefault("DUCKDB_PATH", ":memory:")
os.environ.setdefault("VECTOR_DB_PATH", "/tmp/test_vector_store")
os.environ.setdefault("SEARXNG_URL", "http://localhost:8080")
os.environ.setdefault("POLYMARKET_CLOB_URL", "https://clob.polymarket.com")
os.environ.setdefault("POLYMARKET_WS_URL", "wss://ws-subscriptions-clob.polymarket.com/ws")
os.environ.setdefault("LLM_REASONING", "openrouter/anthropic/claude-sonnet-4-5")
os.environ.setdefault("LLM_FAST", "openrouter/anthropic/claude-haiku-4-5")
os.environ.setdefault("LLM_REFLECTION", "openrouter/deepseek/deepseek-chat")
os.environ.setdefault("LLM_BASE_URL", "https://openrouter.ai/api/v1")
os.environ.setdefault("EMBEDDING_MODEL", "nomic-ai/nomic-embed-text-v2-moe")
