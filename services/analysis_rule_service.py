"""Rule scoring helpers for commercial analysis modules."""

DEFAULT_RULE_WEIGHTS = {"avg_days": 40, "avg_sales": 30, "avg_price": 20, "asin_count": 10}
DEFAULT_RULE_TRIM = {"lower": 5, "upper": 95}

RULE_WEIGHT_LABELS = {
    "avg_days": "平均上架天数",
    "avg_sales": "平均月销量",
    "avg_price": "平均售价",
    "asin_count": "ASIN数量",
}

RULE_WEIGHT_TIPS = {
    "avg_days": "越短越好，代表新品机会更强",
    "avg_sales": "越高越好，代表需求验证更充分",
    "avg_price": "越高越好，代表价格空间和利润空间更好",
    "asin_count": "越少越好，代表竞争密度更低",
}

CONFIDENCE_TARGET_ASINS = 8
CONFIDENCE_RULE_TEXT = (
    f"置信度按样本 ASIN 数量单独计算，参考阈值为 {CONFIDENCE_TARGET_ASINS} 个 ASIN；"
    "只提示当前结论可靠性，不参与机会分。"
)


def scoring_method_label(trim: dict | None = None) -> str:
    trim = normalize_rule_trim(trim)
    return f"P{trim['lower']}-P{trim['upper']}截尾 + 百分位排名 + 固定权重加权"


def normalize_rule_weights(raw: dict | None, trim: dict | None = None) -> dict:
    """Normalize user-provided opportunity weights to a validated config."""
    raw = raw or {}
    trim_config = normalize_rule_trim(trim)
    values = {}
    for key, default in DEFAULT_RULE_WEIGHTS.items():
        try:
            value = int(float(raw.get(key, default)))
        except Exception:
            value = default
        values[key] = max(0, min(100, value))
    if sum(values.values()) != 100:
        values = DEFAULT_RULE_WEIGHTS.copy()
    return {
        "weights": values,
        "labels": RULE_WEIGHT_LABELS,
        "tips": RULE_WEIGHT_TIPS,
        "total": sum(values.values()),
        "formula": (
            f"机会分 = 上架天数 × {values['avg_days']}% + "
            f"月销量 × {values['avg_sales']}% + "
            f"售价 × {values['avg_price']}% + "
            f"ASIN数量 × {values['asin_count']}%"
        ),
        "trim": trim_config,
        "scoring_method": scoring_method_label(trim_config),
        "confidence_rule": CONFIDENCE_RULE_TEXT,
    }


def normalize_rule_trim(raw: dict | None) -> dict:
    """Normalize user-provided winsorization percentiles."""
    raw = raw or {}
    try:
        lower = int(float(raw.get("lower", DEFAULT_RULE_TRIM["lower"])))
    except Exception:
        lower = DEFAULT_RULE_TRIM["lower"]
    try:
        upper = int(float(raw.get("upper", DEFAULT_RULE_TRIM["upper"])))
    except Exception:
        upper = DEFAULT_RULE_TRIM["upper"]

    lower = max(0, min(49, lower))
    upper = max(51, min(100, upper))
    if lower >= upper:
        lower = DEFAULT_RULE_TRIM["lower"]
        upper = DEFAULT_RULE_TRIM["upper"]
    return {
        "lower": lower,
        "upper": upper,
        "label": f"P{lower}-P{upper}",
        "tip": "截尾用于压制极端值影响，默认 P5-P95；低位越高/高位越低，算法越保守。",
    }


def weight_ratios(weight_config: dict) -> dict:
    """Convert percent weights to ratios for scoring."""
    return {
        key: value / 100
        for key, value in (weight_config.get("weights") or DEFAULT_RULE_WEIGHTS).items()
    }


def score_rows(
    rows: list[dict],
    weights: dict,
    limit: int | None = 3,
    trim: dict | None = None,
) -> list[dict]:
    """Return scored copies of aggregation rows sorted by opportunity score."""
    valid = [dict(row) for row in rows]
    if not valid:
        return []
    weights = normalize_weight_ratios(weights)
    trim = normalize_rule_trim(trim)
    method = scoring_method_label(trim)
    metric_scores = {
        "avg_days": winsorized_percentile_scores(valid, "avg_days", higher_is_better=False, trim=trim),
        "avg_sales": winsorized_percentile_scores(valid, "avg_sales", higher_is_better=True, trim=trim),
        "avg_price": winsorized_percentile_scores(valid, "avg_price", higher_is_better=True, trim=trim),
        "asin_count": winsorized_percentile_scores(valid, "asin_count", higher_is_better=False, trim=trim),
    }
    scored = []
    for index, row in enumerate(valid):
        scores = {
            key: metric_scores.get(key, [0.5] * len(valid))[index]
            for key in DEFAULT_RULE_WEIGHTS
        }
        contributions = {
            key: round(scores.get(key, 0) * weight * 100, 1)
            for key, weight in weights.items()
        }
        score = sum(scores.get(key, 0) * weight for key, weight in weights.items())
        row["opportunity_score"] = round(score * 100, 1)
        row["_module_score"] = row["opportunity_score"]
        row["score_breakdown"] = {
            "method": method,
            "trim": {"lower": trim["lower"], "upper": trim["upper"]},
            "components": {key: round(value * 100, 1) for key, value in scores.items()},
            "contributions": contributions,
            "text": (
                f"百分位贡献：上架{contributions.get('avg_days', 0)} + "
                f"月销{contributions.get('avg_sales', 0)} + "
                f"售价{contributions.get('avg_price', 0)} + "
                f"ASIN{contributions.get('asin_count', 0)}"
            ),
        }
        confidence = confidence_from_sample(row.get("asin_count", 0))
        row["confidence_score"] = confidence["score"]
        row["confidence_level"] = confidence["level"]
        row["confidence_text"] = confidence["text"]
        scored.append(row)
    scored = sorted(scored, key=lambda r: r.get("opportunity_score", 0), reverse=True)
    return scored[:limit] if limit else scored


def apply_rule_scores(rows: list[dict], weights: dict, trim: dict | None = None) -> list[dict]:
    """Score every row without truncating the result set."""
    return score_rows(rows, weights, None, trim)


def normalize_weight_ratios(weights: dict | None) -> dict:
    """Accept either 40/30/20/10 percent weights or 0.4/0.3/0.2/0.1 ratios."""
    weights = weights or weight_ratios(normalize_rule_weights({}))
    cleaned = {}
    for key in DEFAULT_RULE_WEIGHTS:
        try:
            cleaned[key] = max(0, float(weights.get(key, 0)))
        except Exception:
            cleaned[key] = 0
    total = sum(cleaned.values())
    if total > 1.5:
        cleaned = {key: value / 100 for key, value in cleaned.items()}
        total = sum(cleaned.values())
    if total <= 0:
        return weight_ratios(normalize_rule_weights({}))
    if abs(total - 1) > 0.001:
        cleaned = {key: value / total for key, value in cleaned.items()}
    return cleaned


def confidence_from_sample(asin_count: int | float | str) -> dict:
    """Calculate reliability from sample size without changing opportunity score."""
    try:
        count = max(0, float(asin_count or 0))
    except Exception:
        count = 0
    score = min(100, round((count / CONFIDENCE_TARGET_ASINS) ** 0.5 * 100, 1)) if count else 0
    if score >= 75:
        level = "高"
    elif score >= 45:
        level = "中"
    else:
        level = "低"
    return {
        "score": score,
        "level": level,
        "text": (
            f"样本 {int(count)} 个 ASIN，置信度{level}；"
            f"参考阈值 {CONFIDENCE_TARGET_ASINS} 个 ASIN，只提示可靠性，不参与机会分"
        ),
    }


def winsorized_percentile_scores(
    rows: list[dict],
    key: str,
    higher_is_better: bool,
    trim: dict | None = None,
) -> list[float]:
    """Score rows by percentile rank after configurable winsorization."""
    trim = normalize_rule_trim(trim)
    values = [_score_value(row, key) for row in rows]
    numeric_values = [value for value in values if value is not None]
    if not numeric_values:
        return [0.5 for _ in rows]
    low = percentile(numeric_values, trim["lower"])
    high = percentile(numeric_values, trim["upper"])
    clipped = [
        min(max(value, low), high) if value is not None else None
        for value in values
    ]
    valid_clipped = [value for value in clipped if value is not None]
    if len(set(valid_clipped)) <= 1:
        return [0.5 if value is not None else 0 for value in clipped]

    ascending = sorted(valid_clipped)
    ranks = average_ranks(ascending)
    denominator = max(len(valid_clipped) - 1, 1)
    score_by_value = {
        value: (rank - 1) / denominator
        for value, rank in ranks.items()
    }
    scores = []
    for value in clipped:
        if value is None:
            scores.append(0)
            continue
        score = score_by_value.get(value, 0.5)
        scores.append(score if higher_is_better else 1 - score)
    return scores


def percentile(values: list[float], percent: float) -> float:
    """Return a linear-interpolated percentile."""
    if not values:
        return 0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * percent / 100
    lower_index = int(position)
    upper_index = min(lower_index + 1, len(ordered) - 1)
    fraction = position - lower_index
    return ordered[lower_index] + (ordered[upper_index] - ordered[lower_index]) * fraction


def average_ranks(sorted_values: list[float]) -> dict[float, float]:
    """Return 1-based average ranks for sorted values, sharing rank across ties."""
    ranks = {}
    index = 0
    while index < len(sorted_values):
        value = sorted_values[index]
        end = index
        while end + 1 < len(sorted_values) and sorted_values[end + 1] == value:
            end += 1
        ranks[value] = ((index + 1) + (end + 1)) / 2
        index = end + 1
    return ranks


def _score_value(row: dict, key: str) -> float | None:
    try:
        value = float(row.get(key) or 0)
    except Exception:
        return None
    if key == "avg_days" and value <= 0:
        return None
    return value
