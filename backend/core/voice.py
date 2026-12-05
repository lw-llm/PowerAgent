# backend/core/voice.py
# 语音能力：ASR（录音转文字）与 TTS（文字转语音）。
# 这里按 OpenAI 兼容协议调用，换供应商只需改 .env.local 里的 base_url / model。

from __future__ import annotations

import httpx

from backend.config import get_settings
from backend.core.logger import get_logger

logger = get_logger(__name__)


class VoiceNotConfigured(RuntimeError):
    """没有配置 ASR/TTS 的 API Key。"""

    def __init__(self, service: str):
        self.service = service
        super().__init__(f"{service} 未配置")


class VoiceProviderError(RuntimeError):
    """语音服务调用失败（网络、鉴权、上游 4xx/5xx、返回格式异常）。"""


def _endpoint(base_url: str, path: str) -> str:
    """拼出完整接口地址，兼容 base_url 末尾带不带 /。"""
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _auth_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"}


async def transcribe_audio(
    filename: str,
    content: bytes,
    content_type: str,
) -> str:
    """调用兼容 OpenAI /audio/transcriptions 的接口，返回识别文本。"""
    settings = get_settings()
    if not settings.voice_asr_api_key:
        raise VoiceNotConfigured("ASR")

    data = {
        "model": settings.voice_asr_model,
        "language": settings.voice_asr_language,
        "response_format": "json",
    }
    files = {"file": (filename, content, content_type)}

    try:
        async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
            resp = await client.post(
                _endpoint(settings.voice_asr_base_url, "/audio/transcriptions"),
                headers=_auth_headers(settings.voice_asr_api_key),
                data=data,
                files=files,
            )
    except httpx.HTTPError as e:
        logger.warning("voice.asr_request_failed | error=%s", e)
        raise VoiceProviderError("ASR 请求失败") from e

    if resp.status_code >= 400:
        logger.warning(
            "voice.asr_http_error | status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        raise VoiceProviderError("ASR 服务返回错误")

    try:
        payload = resp.json()
    except ValueError as e:
        logger.warning("voice.asr_bad_json | body=%s", resp.text[:300])
        raise VoiceProviderError("ASR 返回格式异常") from e

    # OpenAI 是 {"text": "..."}；部分兼容实现会包一层 data/result
    text = payload.get("text")
    if not text and isinstance(payload.get("data"), dict):
        text = payload["data"].get("text")
    if not text and isinstance(payload.get("result"), dict):
        text = payload["result"].get("text")
    if not isinstance(text, str) or not text.strip():
        logger.warning("voice.asr_empty_text | payload=%s", str(payload)[:300])
        raise VoiceProviderError("没有识别到文字")

    return text.strip()


async def synthesize_speech(text: str) -> bytes:
    """调用兼容 OpenAI /audio/speech 的接口，返回音频字节（默认 mp3）。"""
    settings = get_settings()
    if not settings.voice_tts_api_key:
        raise VoiceNotConfigured("TTS")

    payload = {
        "model": settings.voice_tts_model,
        "voice": settings.voice_tts_voice,
        "input": text,
        "response_format": "mp3",
    }

    try:
        async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
            resp = await client.post(
                _endpoint(settings.voice_tts_base_url, "/audio/speech"),
                headers=_auth_headers(settings.voice_tts_api_key),
                json=payload,
            )
    except httpx.HTTPError as e:
        logger.warning("voice.tts_request_failed | error=%s", e)
        raise VoiceProviderError("TTS 请求失败") from e

    if resp.status_code >= 400 or not resp.content:
        logger.warning(
            "voice.tts_http_error | status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        raise VoiceProviderError("TTS 服务返回错误")

    content_type = resp.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        # 有些兼容服务出错时仍返回 200 + JSON，不能让前端把 JSON 当音频播
        logger.warning("voice.tts_json_response | body=%s", resp.text[:300])
        raise VoiceProviderError("TTS 返回的不是音频")

    return resp.content
