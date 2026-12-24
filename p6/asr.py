"""本地离线语音识别（faster-whisper），供工作台语音输入使用。

模型按需加载并常驻进程，首次转写会下载模型；可通过 P6_ASR_MODEL / P6_ASR_LANGUAGE
覆盖模型名称与识别语言。缺失依赖或模型时返回可读错误，不影响其他 P6 接口。
"""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any

MODEL_NAME = os.environ.get("P6_ASR_MODEL", "Systran/faster-whisper-small")
LANGUAGE = os.environ.get("P6_ASR_LANGUAGE", "zh")
MAX_AUDIO_BYTES = 8 * 1024 * 1024
_ALLOWED_SUFFIXES = {".webm", ".ogg", ".wav", ".mp3", ".mp4", ".m4a", ".flac"}

_lock = threading.Lock()
_model: Any = None


def _get_model() -> Any:
    global _model
    if _model is not None:
        return _model
    with _lock:
        if _model is not None:
            return _model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "本地语音识别依赖未安装，请执行 python -m pip install faster-whisper"
            ) from exc
        try:
            _model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8")
        except Exception as exc:
            raise RuntimeError(f"本地语音识别模型加载失败：{type(exc).__name__}: {str(exc)[:200]}") from exc
        return _model


def transcribe_audio(data: bytes, filename: str = "voice.webm") -> dict[str, Any]:
    """把录音字节转写为文字；使用本地模型，不调用外部语音服务。"""
    if not data:
        raise ValueError("音频数据为空，请重新录音")
    if len(data) > MAX_AUDIO_BYTES:
        raise ValueError("音频文件不能超过 8 MB，请缩短录音时长")
    suffix = Path(filename or "voice.webm").suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        suffix = ".webm"
    model = _get_model()
    fd, tmp = tempfile.mkstemp(suffix=suffix, prefix="p6-asr-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        segments, info = model.transcribe(
            tmp,
            language=LANGUAGE or None,
            beam_size=5,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        text = "".join(seg.text for seg in segments).strip()
        return {
            "text": text,
            "language": getattr(info, "language", LANGUAGE),
            "duration": round(float(getattr(info, "duration", 0.0) or 0.0), 2),
            "model": MODEL_NAME,
        }
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
