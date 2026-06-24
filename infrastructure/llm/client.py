from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Type

import litellm
from litellm import acompletion
from pydantic import BaseModel, ValidationError

from config.settings import settings
from langchain_core.tools import BaseTool

from config.constants import (
    LLM_MAX_RETRIES,
    LLM_RETRY_BASE_DELAY,
    LLM_RETRY_BACKOFF_FACTOR,
    LLM_RETRY_MAX_DELAY,
    LLM_JSON_MAX_RETRIES,
    LLM_503_MAX_ROUNDS,
    LLM_503_ROUND_DELAY,
    LLM_REQUEST_TIMEOUT,
    TOOL_CALL_MAX_ROUNDS,
)
from core.exceptions import (
    LLMRateLimitError,
    LLMResponseFormatError,
    LLMAllKeysExhaustedError,
)

logger = logging.getLogger(__name__)

# Silenciar logs verbosos de litellm en producción
litellm.suppress_debug_info = True

_KNOWN_PROVIDERS = ("openrouter/", "gemini/", "openai/", "anthropic/", "deepseek/")


# ---------------------------------------------------------------------------
# Key pool — failover automático entre keys del mismo provider
# ---------------------------------------------------------------------------

class _KeyPool:
    """Rota entre API keys disponibles para un provider ante 429."""

    def __init__(self, keys: list[str]) -> None:
        self._keys = keys
        self._index = 0

    @property
    def current(self) -> str:
        return self._keys[self._index]

    def rotate(self) -> str | None:
        """Avanza a la siguiente key. Retorna None si ya se agotaron todas."""
        next_idx = self._index + 1
        if next_idx >= len(self._keys):
            return None
        self._index = next_idx
        logger.info("Key pool — rotando a key #%d", self._index + 1)
        return self._keys[self._index]

    def reset(self) -> None:
        """Vuelve a la primera key (para el siguiente ciclo)."""
        self._index = 0

    def __len__(self) -> int:
        return len(self._keys)


def _build_gemini_key_pool() -> _KeyPool:
    keys = []
    if settings.gemini_api_key:
        keys.append(settings.gemini_api_key)
    if settings.gemini_api_key_secondary:
        keys.append(settings.gemini_api_key_secondary)
    return _KeyPool(keys)


# Pool inicializado lazy (primera llamada)
_gemini_pool: _KeyPool | None = None


def _get_gemini_pool() -> _KeyPool:
    global _gemini_pool
    if _gemini_pool is None:
        _gemini_pool = _build_gemini_key_pool()
    return _gemini_pool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_model_id(model_name: str) -> str:
    """Devuelve el model_id tal cual si ya tiene prefijo de provider conocido."""
    if any(model_name.startswith(p) for p in _KNOWN_PROVIDERS):
        return model_name
    if settings.llm_base_url:
        return f"openrouter/{model_name}"
    return model_name


def _resolve_api_key(model_id: str) -> str | None:
    """Selecciona la API key según el provider del modelo."""
    if model_id.startswith("gemini/"):
        return _get_gemini_pool().current
    return settings.openrouter_api_key


def _merge_system_into_user(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Fusiona mensajes system+user en un solo user para modelos que no manejan bien system_instruction.

    Gemini 3.x a veces retorna None cuando recibe system como rol separado.
    """
    if not messages or messages[0]["role"] != "system":
        return messages

    system_content = messages[0]["content"]
    merged = list(messages[1:])

    if merged and merged[0]["role"] == "user":
        merged[0] = {
            "role": "user",
            "content": f"{system_content}\n\n---\n\n{merged[0]['content']}",
        }
    else:
        merged.insert(0, {"role": "user", "content": system_content})

    return merged


def _adjust_temperature(model_id: str, temperature: float) -> float:
    """Fuerza temperature=1.0 para modelos Gemini 3.x que lo requieren."""
    if "gemini-3" in model_id and temperature < 1.0:
        logger.debug("Gemini 3.x detectado — forzando temperature=1.0 (era %.2f)", temperature)
        return 1.0
    return temperature


def _is_retryable_error(exc: Exception) -> bool:
    """Detecta si el error es retryable (429 rate limit, 503 unavailable, 500 server error)."""
    if isinstance(exc, litellm.RateLimitError):
        return True
    if isinstance(exc, litellm.ServiceUnavailableError):
        return True
    if isinstance(exc, litellm.InternalServerError):
        return True
    status = getattr(exc, "status_code", None)
    return status in (429, 500, 503)


# ---------------------------------------------------------------------------
# Core: chat con retry 429 + failover de keys
# ---------------------------------------------------------------------------

async def chat(
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 2048,
    **kwargs: Any,
) -> str:
    """Llamada LLM unificada vía LiteLLM.

    Retry automático con backoff exponencial ante 429.
    Si la key actual se satura, rota a la secundaria antes de reintentar.
    """
    model_id = _build_model_id(model)
    temperature = _adjust_temperature(model_id, temperature)
    if "gemini-3" in model_id:
        messages = _merge_system_into_user(messages)

    last_exc: Exception | None = None
    is_gemini = model_id.startswith("gemini/")

    # Rondas externas: cada ronda agota el pool completo de keys.
    # Ante 503 persistente, esperamos LLM_503_ROUND_DELAY entre rondas.
    for round_num in range(1, LLM_503_MAX_ROUNDS + 1):
        if is_gemini:
            _get_gemini_pool().reset()

        delay = LLM_RETRY_BASE_DELAY

        for attempt in range(1, LLM_MAX_RETRIES + 1):
            api_key = _resolve_api_key(model_id)

            call_kwargs: dict[str, Any] = {
                "model": model_id,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "api_key": api_key,
                "timeout": LLM_REQUEST_TIMEOUT,
                **kwargs,
            }
            if settings.llm_base_url and not model_id.startswith("gemini/"):
                call_kwargs["api_base"] = settings.llm_base_url

            try:
                response = await acompletion(**call_kwargs)

                content = response.choices[0].message.content
                if content is None:
                    logger.warning(
                        "LLM returned None content (round %d attempt %d) — retrying",
                        round_num, attempt,
                    )
                    if attempt < LLM_MAX_RETRIES:
                        await asyncio.sleep(delay)
                        delay = min(delay * LLM_RETRY_BACKOFF_FACTOR, LLM_RETRY_MAX_DELAY)
                        continue
                    raise LLMResponseFormatError("LLM returned None content after all retries")

                logger.debug(
                    "LLM call | model=%s | tokens_in=%d | tokens_out=%d",
                    model_id,
                    response.usage.prompt_tokens,
                    response.usage.completion_tokens,
                )
                return content

            except (LLMResponseFormatError, LLMAllKeysExhaustedError):
                raise

            except Exception as exc:
                last_exc = exc

                if _is_retryable_error(exc):
                    # Rotar key antes de hacer backoff
                    if is_gemini:
                        next_key = _get_gemini_pool().rotate()
                        if next_key is not None:
                            logger.warning(
                                "Retryable error — failover a key #%d (round %d attempt %d/%d)",
                                _get_gemini_pool()._index + 1, round_num, attempt, LLM_MAX_RETRIES,
                            )
                            continue  # reintentar inmediatamente con nueva key

                    if attempt < LLM_MAX_RETRIES:
                        logger.warning(
                            "Retryable error %s (round %d attempt %d/%d) — retry in %.1fs",
                            type(exc).__name__, round_num, attempt, LLM_MAX_RETRIES, delay,
                        )
                        await asyncio.sleep(delay)
                        delay = min(delay * LLM_RETRY_BACKOFF_FACTOR, LLM_RETRY_MAX_DELAY)
                        if is_gemini:
                            _get_gemini_pool().reset()
                else:
                    # Error no retryable: no reintentar
                    raise

        # Pool agotado en esta ronda — si quedan rondas, esperar y reintentar
        if round_num < LLM_503_MAX_ROUNDS:
            logger.warning(
                "503 persistente — todas las keys fallaron (round %d/%d) — esperando %.0fs antes de reintentar",
                round_num, LLM_503_MAX_ROUNDS, LLM_503_ROUND_DELAY,
            )
            await asyncio.sleep(LLM_503_ROUND_DELAY)

    raise LLMAllKeysExhaustedError(
        f"Todas las keys agotadas tras {LLM_503_MAX_ROUNDS} rondas × {LLM_MAX_RETRIES} intentos: {last_exc}"
    )


# ---------------------------------------------------------------------------
# chat_json — retry si la respuesta no es JSON válido o no pasa schema
# ---------------------------------------------------------------------------

async def chat_json(
    model: str,
    messages: list[dict[str, str]],
    schema: Type[BaseModel] | None = None,
    temperature: float = 0.3,
    max_tokens: int = 2048,
    **kwargs: Any,
) -> dict[str, Any]:
    """Llamada LLM que exige respuesta JSON válida.

    Si se proporciona un schema Pydantic, valida la respuesta contra él.
    Reintenta hasta LLM_JSON_MAX_RETRIES veces con un prompt de corrección.

    Args:
        model:       ID del modelo.
        messages:    Mensajes (deben pedir JSON en el prompt).
        schema:      Modelo Pydantic para validar la respuesta (opcional).
        temperature: Más baja por defecto para JSON.
        max_tokens:  Límite de tokens.

    Returns:
        dict parseado de la respuesta JSON.

    Raises:
        LLMResponseFormatError: si tras todos los reintentos no produce JSON válido.
    """
    current_messages = list(messages)
    last_error: str = ""

    for attempt in range(1, LLM_JSON_MAX_RETRIES + 1):
        raw = await chat(model, current_messages, temperature=temperature, max_tokens=max_tokens, **kwargs)

        # Extraer bloque JSON si viene envuelto en ```json ... ```
        cleaned = _extract_json_block(raw)

        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            last_error = f"JSON inválido: {exc}"
            logger.warning(
                "chat_json attempt %d/%d — %s",
                attempt, LLM_JSON_MAX_RETRIES, last_error,
            )
            current_messages = _append_correction(current_messages, raw, last_error)
            continue

        if schema is not None:
            try:
                schema.model_validate(parsed)
            except ValidationError as exc:
                last_error = f"Schema inválido: {exc.error_count()} errores — {exc.errors()[0]['msg']}"
                logger.warning(
                    "chat_json attempt %d/%d — %s",
                    attempt, LLM_JSON_MAX_RETRIES, last_error,
                )
                current_messages = _append_correction(current_messages, raw, last_error)
                continue

        return parsed

    raise LLMResponseFormatError(
        f"No se obtuvo JSON válido tras {LLM_JSON_MAX_RETRIES} intentos. Último error: {last_error}"
    )


def _extract_json_block(text: str) -> str:
    """Extrae JSON de un bloque ```json ... ``` o devuelve el texto tal cual."""
    text = text.strip()
    if text.startswith("```"):
        # Quitar primera línea (```json) y última (```)
        lines = text.split("\n")
        start = 1
        end = len(lines) - 1 if lines[-1].strip() == "```" else len(lines)
        return "\n".join(lines[start:end]).strip()
    return text


def _append_correction(
    messages: list[dict[str, str]],
    bad_response: str,
    error: str,
) -> list[dict[str, str]]:
    """Agrega la respuesta mala + instrucción de corrección al historial."""
    return messages + [
        {"role": "assistant", "content": bad_response},
        {
            "role": "user",
            "content": (
                f"Tu respuesta anterior tiene un error de formato: {error}\n"
                "Por favor responde SOLO con JSON válido, sin texto adicional ni markdown."
            ),
        },
    ]


# ---------------------------------------------------------------------------
# Tool calling — agentic loop
# ---------------------------------------------------------------------------

def _langchain_tools_to_openai_schema(tools: list[BaseTool]) -> list[dict]:
    """Convierte tools de langchain @tool al formato OpenAI function calling."""
    schemas = []
    for t in tools:
        schema = {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.args_schema.model_json_schema() if t.args_schema else {"type": "object", "properties": {}},
            },
        }
        schemas.append(schema)
    return schemas


async def _execute_tool_call(tool_call: Any, tools_map: dict[str, BaseTool]) -> str:
    """Ejecuta un tool call y devuelve el resultado como string."""
    func_name = tool_call.function.name
    try:
        args = json.loads(tool_call.function.arguments)
    except json.JSONDecodeError:
        return f"Error: invalid JSON arguments for {func_name}"

    tool = tools_map.get(func_name)
    if tool is None:
        return f"Error: unknown tool '{func_name}'"

    try:
        result = await tool.ainvoke(args)
        if isinstance(result, (dict, list)):
            return json.dumps(result, ensure_ascii=False, default=str)
        return str(result)
    except Exception as e:
        logger.warning("Tool %s failed: %s", func_name, e)
        return f"Error executing {func_name}: {e}"


async def chat_with_tools(
    model: str,
    messages: list[dict[str, Any]],
    tools: list[BaseTool],
    temperature: float = 0.7,
    max_tokens: int = 4096,
    **kwargs: Any,
) -> str:
    """Llamada LLM con tool calling en loop.

    El LLM puede invocar tools disponibles. Se ejecutan y el resultado
    se devuelve al LLM para que continúe razonando. Repite hasta que
    el LLM responda con texto final (sin tool calls).

    Args:
        model:       ID del modelo (con o sin prefijo de provider).
        messages:    Mensajes iniciales (system + user).
        tools:       Lista de tools langchain (@tool decorated).
        temperature: Temperatura del modelo.
        max_tokens:  Límite de tokens por llamada.

    Returns:
        Respuesta final del LLM (texto).
    """
    model_id = _build_model_id(model)
    temperature = _adjust_temperature(model_id, temperature)
    if "gemini-3" in model_id:
        messages = _merge_system_into_user(messages)

    openai_tools = _langchain_tools_to_openai_schema(tools)
    tools_map = {t.name: t for t in tools}
    current_messages = list(messages)

    for round_num in range(1, TOOL_CALL_MAX_ROUNDS + 1):
        # Reset key pool al inicio de cada llamada
        if model_id.startswith("gemini/"):
            _get_gemini_pool().reset()

        api_key = _resolve_api_key(model_id)
        call_kwargs: dict[str, Any] = {
            "model": model_id,
            "messages": current_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "api_key": api_key,
            "tools": openai_tools,
            "timeout": LLM_REQUEST_TIMEOUT,
            **kwargs,
        }
        if settings.llm_base_url and not model_id.startswith("gemini/"):
            call_kwargs["api_base"] = settings.llm_base_url

        # Retry loop interno para errores transitorios
        delay = LLM_RETRY_BASE_DELAY
        response = None
        for attempt in range(1, LLM_MAX_RETRIES + 1):
            try:
                response = await acompletion(**call_kwargs)
                break
            except Exception as exc:
                if _is_retryable_error(exc) and attempt < LLM_MAX_RETRIES:
                    if model_id.startswith("gemini/"):
                        next_key = _get_gemini_pool().rotate()
                        if next_key is not None:
                            call_kwargs["api_key"] = next_key
                            continue
                        _get_gemini_pool().reset()
                    logger.warning(
                        "Retryable error %s (attempt %d/%d) — retry in %.1fs",
                        type(exc).__name__, attempt, LLM_MAX_RETRIES, delay,
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * LLM_RETRY_BACKOFF_FACTOR, LLM_RETRY_MAX_DELAY)
                    call_kwargs["api_key"] = _resolve_api_key(model_id)
                else:
                    raise

        if response is None:
            raise LLMAllKeysExhaustedError("No response after all retries in tool calling loop")

        choice = response.choices[0]
        message = choice.message

        # Si no hay tool calls → respuesta final
        if not message.tool_calls:
            content = message.content
            if content is None:
                logger.warning("LLM returned None content in tool calling round %d", round_num)
                return ""
            logger.debug(
                "Tool calling complete | model=%s | rounds=%d",
                model_id, round_num,
            )
            return content

        # Agregar respuesta del assistant con tool calls
        current_messages.append(message.model_dump())

        # Ejecutar cada tool call y agregar resultados
        for tc in message.tool_calls:
            logger.info("Tool call: %s(%s)", tc.function.name, tc.function.arguments[:100])
            result = await _execute_tool_call(tc, tools_map)
            current_messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result,
            })

    # Se agotaron las rondas — pedir respuesta final sin tools
    logger.warning("Tool calling max rounds (%d) reached — forcing final response", TOOL_CALL_MAX_ROUNDS)
    synthesis_messages = current_messages + [{
        "role": "user",
        "content": (
            "You have reached the maximum number of search rounds. "
            "Based on ALL the information you have gathered above, "
            "produce your final analysis now. Do not call any more tools. "
            "Write your complete response using only what you already found."
        ),
    }]
    call_kwargs.pop("tools", None)
    call_kwargs["messages"] = synthesis_messages
    call_kwargs["api_key"] = _resolve_api_key(model_id)
    response = await acompletion(**call_kwargs)
    return response.choices[0].message.content or ""


async def chat_fast_with_tools(
    messages: list[dict[str, Any]],
    tools: list[BaseTool],
    **kwargs: Any,
) -> str:
    """Modelo rápido con tool calling."""
    return await chat_with_tools(settings.llm_fast, messages, tools, **kwargs)


async def chat_reasoning_with_tools(
    messages: list[dict[str, Any]],
    tools: list[BaseTool],
    **kwargs: Any,
) -> str:
    """Modelo de razonamiento con tool calling."""
    return await chat_with_tools(settings.llm_reasoning, messages, tools, **kwargs)


# ---------------------------------------------------------------------------
# Shortcuts por rol
# ---------------------------------------------------------------------------

async def chat_reasoning(
    messages: list[dict[str, str]],
    **kwargs: Any,
) -> str:
    """Modelo de razonamiento profundo."""
    return await chat(settings.llm_reasoning, messages, **kwargs)


async def chat_fast(
    messages: list[dict[str, str]],
    **kwargs: Any,
) -> str:
    """Modelo de inferencia rápida."""
    return await chat(settings.llm_fast, messages, **kwargs)


async def chat_reflection(
    messages: list[dict[str, str]],
    **kwargs: Any,
) -> str:
    """Modelo de reflexión batch."""
    return await chat(settings.llm_reflection, messages, **kwargs)


async def chat_reasoning_json(
    messages: list[dict[str, str]],
    schema: Type[BaseModel] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Razonamiento profundo con respuesta JSON validada."""
    return await chat_json(settings.llm_reasoning, messages, schema=schema, **kwargs)


async def chat_fast_json(
    messages: list[dict[str, str]],
    schema: Type[BaseModel] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Inferencia rápida con respuesta JSON validada."""
    return await chat_json(settings.llm_fast, messages, schema=schema, **kwargs)
