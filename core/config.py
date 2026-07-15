"""Shared application configuration and filesystem paths."""

import json
import os
import tempfile

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# APP_DATA_DIR keeps mutable, potentially sensitive data outside the source tree
# in production.  Falling back to BASE_DIR preserves the existing local workflow.
DATA_DIR = os.path.abspath(os.environ.get("APP_DATA_DIR", BASE_DIR))
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
OUTPUT_DIR = os.path.join(DATA_DIR, "outputs")
ANALYSIS_MEDIA_DIR = os.path.join(DATA_DIR, "analysis_media")


def _nonnegative_env_int(name: str, default: int) -> int:
    """Read an optional non-negative integer setting without breaking startup."""
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed >= 0 else default


# Extracted spreadsheet images are disposable cache data, not user records.
ANALYSIS_MEDIA_TTL_SECONDS = _nonnegative_env_int("ANALYSIS_MEDIA_TTL_SECONDS", 7 * 24 * 60 * 60)
ANALYSIS_MEDIA_MAX_BYTES = _nonnegative_env_int("ANALYSIS_MEDIA_MAX_BYTES", 1024 * 1024 * 1024)

PROVIDERS = {
    "deepseek": {
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "default_model": "deepseek-v4-flash",
        "models": ["deepseek-v4-flash", "deepseek-v4-pro", "deepseek-chat", "deepseek-reasoner"],
    },
    "minimax": {
        "name": "MiniMax",
        "base_url": "https://api.minimaxi.com/v1",
        "default_model": "minimax-m2.7",
        "models": ["minimax-m2.7", "MiniMax-M1", "MiniMax-M1-40k"],
    },
    "gemini": {
        "name": "Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-3.5-flash",
        "models": ["gemini-3.5-flash", "gemini-3.1-pro", "gemini-2.5-flash", "gemini-2.5-pro"],
    },
    "doubao": {
        "name": "豆包（字节）",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "ep-xxxxxxxxxx",
        "models": ["ep-xxxxxxxxxx"],
        "hint": "模型名需填写火山方舟控制台的推理接入点 ID（ep-xxx 格式）",
    },
    "qwen": {
        "name": "通义千问（阿里）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen-vl-plus", "qwen-vl-max"],
    },
    "openai": {
        "name": "OpenAI (GPT)",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o",
        "models": ["gpt-4o", "gpt-4o-mini", "o3", "o3-mini", "o4-mini"],
    },
}


def ensure_app_dirs() -> None:
    for directory in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR, ANALYSIS_MEDIA_DIR):
        os.makedirs(directory, mode=0o750, exist_ok=True)


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "api_keys": {"deepseek": "", "minimax": "", "gemini": ""},
        "prompts": {},
        "default_prompt": "",
        "label_cols": ["主题", "功能", "材质", "年龄", "售价区间"],
    }


def save_config(cfg: dict):
    """Persist configuration atomically and restrict its on-disk permissions.

    API keys are stored in this file, so a partial write must never replace a
    valid configuration.  ``os.replace`` is atomic when the temporary file is
    created in the same directory.
    """
    ensure_app_dirs()
    fd, temp_path = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=DATA_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, CONFIG_PATH)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
