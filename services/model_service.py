"""Model health checks and prompt generation helpers."""

from openai import OpenAI


def list_provider_models(provider: str, provider_info: dict, api_key: str = "") -> dict:
    """Fetch current model ids from a provider's OpenAI-compatible /models endpoint."""
    fallback_models = list(provider_info.get("models", []) or [])
    if not api_key:
        return {
            "provider": provider,
            "models": fallback_models,
            "default_model": provider_info.get("default_model", fallback_models[0] if fallback_models else ""),
            "source": "fallback",
            "warning": "未配置 API Key，已使用本地预置模型列表",
        }

    try:
        client = OpenAI(api_key=api_key, base_url=provider_info["base_url"], timeout=20)
        response = client.models.list()
        live_models = []
        for item in getattr(response, "data", []) or []:
            model_id = getattr(item, "id", "") or ""
            if model_id and model_id not in live_models:
                live_models.append(model_id)

        if not live_models:
            raise RuntimeError("厂家接口没有返回模型列表")

        # Put locally curated known models first when they are present, then append new live ids.
        ordered = [model for model in fallback_models if model in live_models]
        ordered.extend([model for model in live_models if model not in ordered])
        default_model = provider_info.get("default_model") or ordered[0]
        if default_model not in ordered:
            default_model = ordered[0]

        return {
            "provider": provider,
            "models": ordered,
            "default_model": default_model,
            "source": "live",
        }
    except Exception as e:
        return {
            "provider": provider,
            "models": fallback_models,
            "default_model": provider_info.get("default_model", fallback_models[0] if fallback_models else ""),
            "source": "fallback",
            "warning": f"获取厂家最新模型失败，已使用本地预置列表：{str(e)}",
        }


def check_model_available(api_key: str, base_url: str, model: str):
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=20)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是一个接口健康检查助手。"},
            {"role": "user", "content": "请回复：OK"},
        ],
        temperature=0,
        max_tokens=64,
    )
    if not response.choices:
        raise RuntimeError("模型接口没有返回 choices")
    return True


def generate_prompt_text(api_key: str, base_url: str, model: str, description: str, label_cols: list) -> str:
    cols_str = "、".join(label_cols) if label_cols else "未指定"
    meta_system_prompt = (
        "你是一个顶级的 AI 提示词工程专家和亚马逊电商运营专家。\n"
        "你的任务是根据用户提供的“打标任务描述”以及“输出标签列”，生成一份极其专业、结构清晰、逻辑严密的系统提示词（System Prompt）。\n\n"
        "生成的目标系统提示词需要符合以下特征和要求：\n"
        "1. 角色设定：将 AI 设定为该商品打标领域的专家，拥有多年的商品数据分析经验。必须深刻理解对应的行业背景与消费心理。\n"
        "2. 任务描述：清晰说明 AI 需要根据输入的商品信息（如商品类目、商品标题、产品卖点、价格等）进行精准打标。\n"
        "3. 维度拆解：针对用户指定的每一个【输出标签列】，分别撰写详细的定义、判断规则和示例。比如：\n"
        "   - 给出清晰、具体的分类/打标要求，避免泛化、无意义的标签（例如：不要输出泛化的\"玩具\"或\"礼物\"之类无区分度的词，要聚焦于具体风格、玩法或功能）。\n"
        "   - 针对可能包含的特定列（例如“售价区间”、“年龄段”），提供科学的区间或标准划分规则。\n"
        "4. 约束条件：强调模型必须严格遵守输出格式，只输出标签结果，绝对不能输出任何解释、分析过程、编号或多余的前后废话。\n"
        "5. 格式规范：要求输出格式严格如下：\n" +
        "\n".join([f"{col}：XXX" for col in label_cols]) + "\n\n"
        "请直接输出生成的系统提示词文本，不要包含任何包裹用的 markdown 格式（如 ```markdown）或前后任何解释性、寒暄的废话。"
    )
    meta_user_content = (
        f"打标任务描述：{description}\n"
        f"输出标签列：{cols_str}\n\n"
        "请直接为我生成符合上述要求的专业系统提示词："
    )
    client = OpenAI(api_key=api_key, base_url=base_url)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": meta_system_prompt},
            {"role": "user", "content": meta_user_content},
        ],
        temperature=0.7,
        max_tokens=2048,
    )
    generated_prompt = (response.choices[0].message.content or "").strip()
    if generated_prompt.startswith("```"):
        lines = generated_prompt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        generated_prompt = "\n".join(lines).strip()
    return generated_prompt
