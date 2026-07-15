"""Provider, configuration, and prompt-generation routes."""

from flask import Blueprint, jsonify, request

from core.config import PROVIDERS, load_config, save_config
from services.model_service import generate_prompt_text, list_provider_models

bp = Blueprint("config_api", __name__)


@bp.route("/api/providers", methods=["GET"])
def get_providers():
    """获取可用模型提供商及其模型列表。"""
    return jsonify(PROVIDERS)


@bp.route("/api/provider_models", methods=["GET"])
def get_provider_models():
    """获取指定厂家当前可用模型列表，优先调用厂家 /models 接口。"""
    provider = request.args.get("provider", "deepseek").strip()
    provider_info = PROVIDERS.get(provider)
    if not provider_info:
        return jsonify({"error": f"未知提供商: {provider}"}), 400

    cfg = load_config()
    api_key = cfg.get("api_keys", {}).get(provider, "")
    return jsonify(list_provider_models(provider, provider_info, api_key))

@bp.route("/api/config", methods=["GET"])
def get_config():
    cfg = load_config()
    # 不返回完整 API key，只返回是否已配置
    safe_keys = {}
    for k, v in cfg.get("api_keys", {}).items():
        safe_keys[k] = ("***" + v[-4:]) if v and len(v) > 4 else ("已配置" if v else "")
    return jsonify({
        "api_keys_masked": safe_keys,
        "prompts": cfg.get("prompts", {}),
        "default_prompt": cfg.get("default_prompt", ""),
        "label_cols": cfg.get("label_cols", []),
    })

@bp.route("/api/config", methods=["POST"])
def update_config():
    data = request.json
    cfg = load_config()

    # 更新 API keys（只更新非空的）
    if "api_keys" in data:
        for k, v in data["api_keys"].items():
            if v:  # 只在有值时更新
                cfg.setdefault("api_keys", {})[k] = v

    if "prompts" in data:
        cfg["prompts"] = data["prompts"]

    if "default_prompt" in data:
        cfg["default_prompt"] = data["default_prompt"]

    if "label_cols" in data:
        cfg["label_cols"] = data["label_cols"]

    save_config(cfg)
    return jsonify({"ok": True})


@bp.route("/api/generate_prompt", methods=["POST"])
def generate_prompt():
    """使用指定的模型与配置，自动生成商品打标系统提示词。"""
    data = request.json or {}
    provider = data.get("provider", "deepseek")
    model = data.get("model", "")
    description = data.get("description", "").strip()
    label_cols = data.get("label_cols", [])

    if not description:
        return jsonify({"error": "请输入打标任务要求"}), 400

    cfg = load_config()
    api_key = cfg.get("api_keys", {}).get(provider, "")
    if not api_key:
        return jsonify({"error": f"未配置 {provider} 的 API Key，请点击右上角设置图标进行配置"}), 400

    provider_info = PROVIDERS.get(provider)
    if not provider_info:
        return jsonify({"error": f"未知提供商: {provider}"}), 400

    if not model:
        model = provider_info["default_model"]

    try:
        generated_prompt = generate_prompt_text(
            api_key=api_key,
            base_url=provider_info["base_url"],
            model=model,
            description=description,
            label_cols=label_cols,
        )
        return jsonify({"prompt": generated_prompt})
    except Exception as e:
        return jsonify({"error": f"调用模型生成失败: {str(e)}"}), 500
