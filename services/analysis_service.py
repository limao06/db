"""Commercial analysis and Excel export response builders."""

import os
import re
import uuid

from flask import Response, jsonify, request

from core.config import load_config
from services.analysis_rule_service import (
    apply_rule_scores,
    normalize_rule_trim,
    normalize_rule_weights,
    score_rows,
    weight_ratios,
)
from services.data_source import data_source
from services.analysis_media_retention import cache_key_for_filename, cleanup_analysis_media
from services.xlsx_image_extract_service import extract_embedded_images_by_row


def analyze_data_response():
    """多维度深度聚合分析 Excel 商品数据，并智能推荐蓝海机会。"""
    data = request.json or {}
    saved_filename = data.get("saved_filename", "")
    user_field_mapping = data.get("field_mapping", {}) or {}
    extension_fields = data.get("extension_fields", []) or []
    raw_rule_weights = data.get("rule_weights", {}) or {}
    raw_rule_trim = data.get("rule_trim", {}) or {}

    rule_trim = normalize_rule_trim(raw_rule_trim)
    weight_config = normalize_rule_weights(raw_rule_weights, rule_trim)
    rule_weights = weight_ratios(weight_config)

    if not saved_filename:
        return jsonify({"error": "未指定分析文件"}), 400

    try:
        import pandas as pd

        # 通过数据源抽象层加载数据（当前为 Excel，后续可切换为数据库）
        source_filepath = ""
        if hasattr(data_source, "_find_file"):
            source_filepath = data_source._find_file(saved_filename) or ""
        df = data_source.load_dataframe(saved_filename)
        df_cols = list(df.columns)
        embedded_images_by_row = {}
        if source_filepath:
            source_filename = os.path.basename(source_filepath)
            cache_key = cache_key_for_filename(source_filename)
            embedded_images_by_row = extract_embedded_images_by_row(
                source_filepath,
                os.path.splitext(source_filename)[0],
            )
            cleanup_analysis_media(protected_keys={cache_key})
        else:
            cleanup_analysis_media()

        def pick_column(key, keywords, exclude_keywords=None):
            selected = user_field_mapping.get(key, "")
            if selected and selected in df_cols:
                return selected
            exclude_keywords = exclude_keywords or []
            for kw in keywords:
                for cl, c in col_map.items():
                    if kw in cl and not any(ex in cl for ex in exclude_keywords):
                        return c
            return ""

        def to_numeric_series(col):
            if not col or col not in df.columns:
                return None
            cleaned = (
                df[col]
                .astype(str)
                .str.replace("%", "", regex=False)
                .str.replace("$", "", regex=False)
                .str.replace(",", "", regex=False)
                .str.replace("—", "", regex=False)
                .str.strip()
            )
            return pd.to_numeric(cleaned, errors='coerce')

        def safe_text(col):
            if not col or col not in df.columns:
                return pd.Series([""] * len(df), index=df.index)
            return df[col].fillna("").astype(str).str.strip()

        def is_url(value):
            return bool(re.match(r"^https?://", str(value).strip(), re.I))

        # 智能匹配列
        mapping = {
            "asin": "",
            "sales": "",
            "price": "",
            "revenue": "",
            "days": "",
            "brand": "",
            "title": "",
            "delivery_method": "",
            "seller_location": "",
            "merchant_name": "",
            "rating_count": "",
            "monthly_rating_count": "",
            "rating": "",
            "review_rate": "",
            "fba_fee": "",
            "margin": "",
            "main_image": "",
            "date": "",
            "tag_theme": "",
            "tag_function": "",
            "tag_material": "",
            "tag_age": "",
            "tag_price_bucket": ""
        }
        col_map = {c.lower().strip(): c for c in df_cols}

        mapping["asin"] = pick_column("asin", ["asin", "产品id", "编码", "商品编码"])
        if not mapping["asin"]:
            mapping["asin"] = df_cols[0]

        mapping["sales"] = pick_column("sales", ["月销量", "销量", "月总销量", "sales", "volume", "30天销量", "30-day sales"])
        if not mapping["sales"]:
            return jsonify({"error": f"表格中缺少'月销量'相关列，无法进行分析。检测到的列有: {df_cols}"}), 400

        mapping["price"] = pick_column("price", ["价格", "售价", "price", "单价", "金额"], ["销售额", "revenue", "增长"])
        if not mapping["price"]:
            return jsonify({"error": f"表格中缺少'价格'相关列，无法进行分析。检测到的列有: {df_cols}"}), 400

        mapping["revenue"] = pick_column("revenue", ["月销售额", "销售额", "revenue", "turnover"], ["增长"])
        mapping["days"] = pick_column("days", ["上架时间天数", "上架天数", "上架天数", "listing days", "days available"])
        mapping["brand"] = pick_column("brand", ["品牌", "brand"], ["链接"])
        mapping["title"] = pick_column("title", ["商品标题", "标题", "title", "product name", "产品名称"])
        mapping["delivery_method"] = pick_column("delivery_method", ["配送方式", "配送", "fulfillment", "配送类型"])
        mapping["seller_location"] = pick_column("seller_location", ["卖家所属地", "卖家所在地", "卖家国家", "店铺国家", "seller country", "seller location", "国家", "country"])
        mapping["merchant_name"] = pick_column("merchant_name", ["商家名称", "卖家名称", "店铺名称", "seller name", "merchant", "seller", "店铺"])
        mapping["rating_count"] = pick_column("rating_count", ["评分数", "评论数", "review count", "ratings count", "reviews"], ["月新增", "新增"])
        mapping["monthly_rating_count"] = pick_column("monthly_rating_count", ["月新增评分数", "月新增评论", "新增评分", "new ratings", "monthly reviews"])
        mapping["rating"] = pick_column("rating", ["评分", "rating", "星级"], ["评分", "新增"])
        mapping["review_rate"] = pick_column("review_rate", ["留评率", "评论率", "review rate"])
        mapping["fba_fee"] = pick_column("fba_fee", ["fba($)", "fba fee", "fba费用", "配送费"])
        mapping["margin"] = pick_column("margin", ["毛利率", "利润率", "margin"])
        mapping["main_image"] = pick_column("main_image", ["主图", "图片", "image", "img", "thumbnail"])
        mapping["date"] = pick_column("date", ["日期", "时间", "date", "月份", "month"])
        mapping["tag_theme"] = pick_column("tag_theme", ["主题"])
        mapping["tag_function"] = pick_column("tag_function", ["功能"])
        mapping["tag_material"] = pick_column("tag_material", ["材质"])
        mapping["tag_age"] = pick_column("tag_age", ["年龄"])
        mapping["tag_price_bucket"] = pick_column("tag_price_bucket", ["售价区间", "价格区间"])
        if not mapping["brand"]:
            mapping["brand"] = "品牌"  # 默认兜底

        def detect_label_columns():
            cfg = load_config()
            configured = [str(c).strip() for c in cfg.get("label_cols", []) if str(c).strip()]
            source_markers = {
                "#", "图片", "asin", "sku", "详细参数", "商品标题", "产品卖点", "商品类目",
                "小类目", "品牌", "价格($)", "prime价格($)", "月销量", "月销售额"
            }
            leading = []
            for col in df_cols:
                normalized = str(col).strip().lower()
                if normalized in source_markers:
                    break
                leading.append(col)

            defaults = ["主题", "功能", "材质", "年龄", "售价区间"]
            candidates = []
            for col in configured + leading + defaults:
                if col in df.columns and col not in candidates:
                    candidates.append(col)
            return candidates

        standard_label_key_map = {
            "主题": "tag_theme",
            "功能": "tag_function",
            "材质": "tag_material",
            "年龄": "tag_age",
            "售价区间": "tag_price_bucket",
        }

        label_column_pairs = []
        used_label_keys = set()
        for idx, label_col in enumerate(detect_label_columns()):
            key = standard_label_key_map.get(label_col, f"tag_custom_{idx}")
            if key in used_label_keys:
                key = f"tag_custom_{idx}_{len(used_label_keys)}"
            used_label_keys.add(key)
            mapping[key] = label_col
            label_column_pairs.append({"label": label_col, "column": label_col, "key": key})

        # 数据预处理
        sales_col = mapping["sales"]
        price_col = mapping["price"]
        asin_col = mapping["asin"]
        brand_col = mapping["brand"]

        df.loc[:, sales_col] = to_numeric_series(sales_col).fillna(0)
        df.loc[:, price_col] = to_numeric_series(price_col).fillna(0)

        # 补全销售额
        if mapping["revenue"] and mapping["revenue"] in df.columns:
            df.loc[:, mapping["revenue"]] = to_numeric_series(mapping["revenue"]).fillna(df[sales_col] * df[price_col])
            revenue_col = mapping["revenue"]
        else:
            df["_temp_revenue"] = df[sales_col] * df[price_col]
            mapping["revenue"] = "_temp_revenue"
            revenue_col = "_temp_revenue"

        # 补全上架天数
        if mapping["days"] and mapping["days"] in df.columns:
            df.loc[:, mapping["days"]] = to_numeric_series(mapping["days"]).fillna(0)
            days_col = mapping["days"]
        else:
            # 尝试通过“上架时间”转换为天数
            date_col = ""
            date_kws = ["上架时间", "上架日期", "listing date", "date first available"]
            for kw in date_kws:
                for cl, c in col_map.items():
                    if kw in cl:
                        date_col = c
                        break
                if date_col:
                    break
            
            if date_col and date_col in df.columns:
                try:
                    df["_temp_days"] = (pd.to_datetime('today') - pd.to_datetime(df[date_col], errors='coerce')).dt.days.fillna(0)
                except Exception:
                    df["_temp_days"] = 0
            else:
                df["_temp_days"] = 0
            mapping["days"] = "_temp_days"
            days_col = "_temp_days"

        total_sales_all = float(df[sales_col].sum())
        total_revenue_all = float(df[revenue_col].sum())

        # 分析各个维度
        dimension_data = {}
        custom_dimensions = []
        for item in extension_fields:
            label = str(item.get("label", "")).strip()
            col = str(item.get("column", "")).strip()
            if label and col in df.columns:
                custom_dimensions.append({"label": label, "column": col})

        target_dimensions = [item["column"] for item in label_column_pairs] + [brand_col]
        target_dimensions.extend([item["column"] for item in custom_dimensions])

        def aggregate_by_dimension(dimension_name):
            if dimension_name not in df.columns:
                return []
            
            # 过滤并提取子集
            sub_df = df[[dimension_name, sales_col, price_col, revenue_col, days_col, asin_col]].copy()
            sub_df = sub_df.dropna(subset=[dimension_name])
            
            metrics_by_label = {}
            for _, row in sub_df.iterrows():
                val = str(row[dimension_name]).strip()
                if not val or val.lower() == "nan" or val.lower() == "未知":
                    continue
                
                # 标准打标字段按完整字段值分析，不拆分“主题/功能/材质/年龄/售价区间”。
                # 用户扩展字段默认允许拆分，便于分析自定义多标签字段。
                standard_whole_value_cols = {
                    item["column"]
                    for item in label_column_pairs
                    if item["label"] in {"主题", "功能", "材质", "年龄", "售价区间"}
                }
                non_split_dimensions = {
                    brand_col,
                    "主题", "功能", "材质", "售价区间", "价格区间", "年龄",
                    *standard_whole_value_cols,
                }
                if dimension_name not in non_split_dimensions:
                    labels = re.split(r'[、,，\+/；;]+', val)
                else:
                    labels = [val]
                
                for label in labels:
                    label = label.strip()
                    if not label or label.lower() == "nan" or label.lower() == "未知":
                        continue
                    if label not in metrics_by_label:
                        metrics_by_label[label] = {
                            "asins": set(),
                            "sales": [],
                            "prices": [],
                            "revenues": [],
                            "days": []
                        }
                    
                    metrics_by_label[label]["asins"].add(row[asin_col])
                    metrics_by_label[label]["sales"].append(float(row[sales_col]))
                    metrics_by_label[label]["prices"].append(float(row[price_col]))
                    metrics_by_label[label]["revenues"].append(float(row[revenue_col]))
                    metrics_by_label[label]["days"].append(float(row[days_col]))

            rows = []
            for label, data in metrics_by_label.items():
                asin_count = len(data["asins"])
                if asin_count == 0:
                    continue
                total_sales = sum(data["sales"])
                avg_sales = round(total_sales / asin_count, 1)
                total_revenue = round(sum(data["revenues"]), 2)
                avg_price = round(sum(data["prices"]) / len(data["prices"]), 2) if data["prices"] else 0
                avg_days = round(sum(data["days"]) / len(data["days"]), 1) if data["days"] else 0
                sales_ratio = round((total_sales / total_sales_all) * 100, 2) if total_sales_all > 0 else 0
                
                rows.append({
                    "name": label,
                    "asin_count": asin_count,
                    "total_sales": int(total_sales),
                    "sales_ratio": sales_ratio,
                    "avg_sales": avg_sales,
                    "total_revenue": total_revenue,
                    "avg_price": avg_price,
                    "avg_days": avg_days
                })
            
            # 按月销量降序排列
            return sorted(rows, key=lambda x: x["total_sales"], reverse=True)

        def aggregate_by_columns(group_cols, limit=None):
            """按多个字段组合聚合，用于数据分析 Sheet 中的布局型模块。"""
            available_cols = [col for col in group_cols if col and col in df.columns]
            if not available_cols:
                return []
            sub_cols = available_cols + [sales_col, price_col, revenue_col, days_col, asin_col]
            sub_df = df[sub_cols].copy().dropna(subset=available_cols, how="all")
            groups = {}
            for _, row in sub_df.iterrows():
                labels = []
                for col in available_cols:
                    value = str(row.get(col, "")).strip()
                    if not value or value.lower() == "nan":
                        value = "未填写"
                    labels.append(value)
                key = tuple(labels)
                if key not in groups:
                    groups[key] = {"asins": set(), "sales": [], "prices": [], "revenues": [], "days": []}
                groups[key]["asins"].add(row[asin_col])
                groups[key]["sales"].append(float(row[sales_col] or 0))
                groups[key]["prices"].append(float(row[price_col] or 0))
                groups[key]["revenues"].append(float(row[revenue_col] or 0))
                groups[key]["days"].append(float(row[days_col] or 0))
            rows = []
            for key, data in groups.items():
                asin_count = len(data["asins"])
                total_sales = sum(data["sales"])
                if asin_count <= 0:
                    continue
                row_obj = {f"group_{idx + 1}": label for idx, label in enumerate(key)}
                row_obj.update({
                    "name": " / ".join(key),
                    "asin_count": asin_count,
                    "total_sales": int(total_sales),
                    "sales_ratio": round((total_sales / total_sales_all) * 100, 2) if total_sales_all > 0 else 0,
                    "avg_sales": round(total_sales / asin_count, 1),
                    "total_revenue": round(sum(data["revenues"]), 2),
                    "avg_price": round(sum(data["prices"]) / len(data["prices"]), 2) if data["prices"] else 0,
                    "avg_days": round(sum(data["days"]) / len(data["days"]), 1) if data["days"] else 0,
                })
                rows.append(row_obj)
            sorted_rows = sorted(rows, key=lambda x: x["total_sales"], reverse=True)
            return sorted_rows[:limit] if limit else sorted_rows

        # 汇总各维度结果
        for dim in target_dimensions:
            dimension_data[dim] = aggregate_by_dimension(dim)

        # 特殊处理品牌：只取前十名，并标记为“品牌占比”
        brand_data = dimension_data.get(brand_col, [])
        brand_data = brand_data[:10]
        
        # 整理出前端标准的统一五个标签维度
        standard_dims = {}
        standard_dim_pairs = [(item["label"], item["column"]) for item in label_column_pairs]
        standard_dim_pairs.append(("品牌占比", brand_col))
        for display_name, source_col in standard_dim_pairs:
            standard_dims[display_name] = dimension_data.get(source_col, []) if display_name != "品牌占比" else brand_data
        for item in custom_dimensions:
            standard_dims[item["label"]] = dimension_data.get(item["column"], [])

        # 蓝海新品入场机会推荐算法
        recommendations = []
        candidates = []
        for display_name, source_col in [(item["label"], item["column"]) for item in label_column_pairs]:
            for g in dimension_data.get(source_col, []):
                candidates.append({
                    "dimension": display_name,
                    **g
                })

        if candidates:
            max_rev = max(c["total_revenue"] for c in candidates) or 1
            min_rev = min(c["total_revenue"] for c in candidates)
            max_asin = max(c["asin_count"] for c in candidates) or 1
            min_asin = min(c["asin_count"] for c in candidates)
            max_price = max(c["avg_price"] for c in candidates) or 1
            min_price = min(c["avg_price"] for c in candidates)
            max_days = max(c["avg_days"] for c in candidates) or 1
            min_days = min(c["avg_days"] for c in candidates)

            for c in candidates:
                # 归一化得分 (销售额高、价格高、ASIN数少、上架天数短 的加分)
                rev_score = (c["total_revenue"] - min_rev) / (max_rev - min_rev + 1)
                asin_score = 1.0 - (c["asin_count"] - min_asin) / (max_asin - min_asin + 1)
                price_score = (c["avg_price"] - min_price) / (max_price - min_price + 1)
                days_score = 1.0 - (c["avg_days"] - min_days) / (max_days - min_days + 1)

                score = (rev_score * 0.3 + price_score * 0.2 + days_score * 0.4 + asin_score * 0.1) * 100
                c["score"] = round(score, 1)

            # 按机会得分降序排列
            sorted_candidates = sorted(candidates, key=lambda x: x["score"], reverse=True)
            
            # 过滤掉一些销量极低（如月销量小于20）的无意义长尾品类，只保留有商业前景的产品
            filtered_candidates = [c for c in sorted_candidates if c["total_sales"] > 20]
            if not filtered_candidates:
                filtered_candidates = sorted_candidates
                
            top_rec = filtered_candidates[:4]

            for r in top_rec:
                if r["score"] >= 80:
                    rating = "⭐⭐⭐⭐⭐ 极佳蓝海切入点"
                    level = "极佳"
                elif r["score"] >= 65:
                    rating = "⭐⭐⭐⭐ 优质入场机会"
                    level = "优秀"
                else:
                    rating = "⭐⭐⭐ 稳健入场机会"
                    level = "中等"

                reason = (
                    f"该维度在全表中表现十分抢眼！其中“{r['name']}”类型仅有 {r['asin_count']} 款在售产品（竞争小），"
                    f"却创造了 {r['total_sales']:,} 件的月销量与 ${r['total_revenue']:,} 的月销售额（需求足）。"
                    f"且平均售价高达 ${r['avg_price']:.2f}，平均上架天数仅为 {r['avg_days']:.1f} 天，"
                    f"证明该品类有新晋爆款快速崛起。利润空间足，强烈推荐作为新品切入方向！"
                )
                recommendations.append({
                    "dimension": r["dimension"],
                    "name": r["name"],
                    "score": r["score"],
                    "rating": rating,
                    "level": level,
                    "asin_count": r["asin_count"],
                    "total_sales": r["total_sales"],
                    "avg_price": r["avg_price"],
                    "avg_days": r["avg_days"],
                    "total_revenue": r["total_revenue"],
                    "reason": reason
                })

        # ── 市场大盘指标 ──────────────────────────────────────────────
        avg_price_all = round(float(df[price_col].mean()), 2) if len(df) > 0 else 0
        avg_sales_per_sku = round(total_sales_all / len(df), 1) if len(df) > 0 else 0
        valid_days_series = df[days_col].where(df[days_col] > 0)
        avg_listing_days_all = round(float(valid_days_series.mean()), 1) if valid_days_series.notna().any() else None
        rating_for_market = to_numeric_series(mapping.get("rating", "")).fillna(0) if mapping.get("rating") else None
        valid_rating_series = rating_for_market.where(rating_for_market > 0) if rating_for_market is not None else None
        avg_rating_all = round(float(valid_rating_series.mean()), 2) if valid_rating_series is not None and valid_rating_series.notna().any() else None

        new_product_mask = (df[days_col] > 0) & (df[days_col] <= 180)
        new_product_count = int(new_product_mask.sum())
        sku_count = len(df)
        new_product_activity_ratio = round(new_product_count / sku_count * 100, 1) if sku_count > 0 else None
        new_product_avg_price = round(float(df.loc[new_product_mask, price_col].mean()), 2) if new_product_count > 0 else None
        if valid_rating_series is not None and new_product_count > 0:
            new_product_rating = valid_rating_series.loc[new_product_mask]
            new_product_avg_rating = round(float(new_product_rating.mean()), 2) if new_product_rating.notna().any() else None
        else:
            new_product_avg_rating = None

        # FBA 配送占比：只看“配送方式”
        fba_ratio = None
        delivery_col = mapping.get("delivery_method", "")
        if delivery_col and delivery_col in df.columns:
            try:
                fba_count = safe_text(delivery_col).str.contains("FBA|亚马逊|Amazon", case=False, na=False).sum()
                fba_ratio = round(fba_count / len(df) * 100, 1) if len(df) > 0 else None
            except Exception:
                pass

        # 中国卖家占比：只看“卖家所属地”
        cn_seller_ratio = None
        seller_location_col = mapping.get("seller_location", "")
        if seller_location_col and seller_location_col in df.columns:
            try:
                cn_count = safe_text(seller_location_col).str.contains("中国|CN|China|Chinese|香港|HK|台湾|TW", case=False, na=False).sum()
                cn_seller_ratio = round(cn_count / len(df) * 100, 1) if len(df) > 0 else None
            except Exception:
                pass

        market = {
            "total_listings": len(df),
            "total_sales": int(total_sales_all),
            "total_gmv": round(total_revenue_all, 2),
            "avg_price": avg_price_all,
            "avg_sales_per_sku": avg_sales_per_sku,
            "avg_listing_days": avg_listing_days_all,
            "avg_rating": avg_rating_all,
            "new_product_count": new_product_count,
            "sku_count": sku_count,
            "new_product_activity_ratio": new_product_activity_ratio,
            "new_product_avg_price": new_product_avg_price,
            "new_product_avg_rating": new_product_avg_rating,
            "fba_ratio": fba_ratio,
            "cn_seller_ratio": cn_seller_ratio,
            "field_mapping": {k: v for k, v in mapping.items() if v}
        }

        # ── 商品级可视化数据：气泡图、主图卡片、评分增长折线 ──────────────
        rating_series = to_numeric_series(mapping.get("rating", "")).fillna(0) if mapping.get("rating") else pd.Series([0] * len(df), index=df.index)
        rating_count_series = to_numeric_series(mapping.get("rating_count", "")).fillna(0) if mapping.get("rating_count") else pd.Series([0] * len(df), index=df.index)
        monthly_rating_series = to_numeric_series(mapping.get("monthly_rating_count", "")).fillna(0) if mapping.get("monthly_rating_count") else pd.Series([0] * len(df), index=df.index)
        review_rate_series = to_numeric_series(mapping.get("review_rate", "")).fillna(0) if mapping.get("review_rate") else pd.Series([0] * len(df), index=df.index)
        fba_fee_series = to_numeric_series(mapping.get("fba_fee", "")).fillna(0) if mapping.get("fba_fee") else pd.Series([0] * len(df), index=df.index)
        margin_series = to_numeric_series(mapping.get("margin", "")).fillna(0) if mapping.get("margin") else pd.Series([0] * len(df), index=df.index)
        title_series = safe_text(mapping.get("title", ""))
        merchant_series = safe_text(mapping.get("merchant_name", "")) if mapping.get("merchant_name") else safe_text(brand_col)
        image_series = safe_text(mapping.get("main_image", ""))
        brand_series = safe_text(brand_col) if brand_col in df.columns else pd.Series([""] * len(df), index=df.index)
        delivery_series = safe_text(mapping.get("delivery_method", ""))
        seller_location_series = safe_text(mapping.get("seller_location", ""))
        tag_series_map = {
            item["key"]: {"label": item["label"], "series": safe_text(item["column"])}
            for item in label_column_pairs
        }

        bubbles = []
        hero_products = []
        trend_points = []
        for idx, row in df.iterrows():
            name = title_series.loc[idx] or str(row.get(asin_col, "")).strip() or f"商品 {idx + 1}"
            image_url = image_series.loc[idx] if is_url(image_series.loc[idx]) else ""
            embedded_image_url = embedded_images_by_row.get(int(idx), "")
            display_image_url = image_url or embedded_image_url
            dynamic_tags = {}
            dynamic_tag_values = {}
            for tag_key, meta in tag_series_map.items():
                tag_value = meta["series"].loc[idx]
                dynamic_tags[meta["label"]] = tag_value
                dynamic_tag_values[tag_key] = tag_value

            item = {
                "asin": str(row.get(asin_col, "")).strip(),
                "name": name[:80],
                "merchant_name": (merchant_series.loc[idx] or "未知商家")[:60],
                "sales": int(float(row[sales_col] or 0)),
                "revenue": round(float(row[revenue_col] or 0), 2),
                "price": round(float(row[price_col] or 0), 2),
                "rating": round(float(rating_series.loc[idx] or 0), 2),
                "rating_count": int(float(rating_count_series.loc[idx] or 0)),
                "monthly_rating_count": int(float(monthly_rating_series.loc[idx] or 0)),
                "review_rate": round(float(review_rate_series.loc[idx] or 0), 2),
                "fba_fee": round(float(fba_fee_series.loc[idx] or 0), 2),
                "margin": round(float(margin_series.loc[idx] or 0), 2),
                "image_url": image_url,
                "embedded_image_url": embedded_image_url,
                "display_image_url": display_image_url,
                "brand": (brand_series.loc[idx] or "未知品牌")[:60],
                "delivery_method": (delivery_series.loc[idx] or "未填写")[:60],
                "seller_location": (seller_location_series.loc[idx] or "未填写")[:60],
                "tags": dynamic_tags,
                "tag_theme": dynamic_tags.get("主题", ""),
                "tag_function": dynamic_tags.get("功能", ""),
                "tag_material": dynamic_tags.get("材质", ""),
                "tag_age": dynamic_tags.get("年龄", ""),
                "tag_price_bucket": dynamic_tags.get("售价区间", ""),
            }
            item.update(dynamic_tag_values)
            if item["rating"] or item["review_rate"] or item["rating_count"] or item["sales"]:
                bubbles.append(item)
            if display_image_url or item["revenue"] or item["sales"]:
                hero_products.append(item)
            if item["monthly_rating_count"] or item["rating_count"]:
                trend_points.append(item)

        distribution_rows = bubbles[:]
        representative_fields = [
            "tag_theme",
            "tag_function",
            "tag_material",
            "tag_age",
            "tag_price_bucket",
            "brand",
        ]
        representative_index = {field: {} for field in representative_fields}
        for product in distribution_rows:
            for field in representative_fields:
                value = str(product.get(field, "")).strip()
                if not value:
                    continue
                representative_index[field].setdefault(value, []).append(product)
        bubbles = sorted(bubbles, key=lambda x: (x["revenue"], x["sales"], x["rating_count"]), reverse=True)[:60]
        hero_products = sorted(hero_products, key=lambda x: (x["revenue"], x["sales"]), reverse=True)[:8]
        trend_points = sorted(trend_points, key=lambda x: (x["monthly_rating_count"], x["rating_count"]), reverse=True)[:20]

        numeric_option_defs = [
            ("sales", "月销量", sales_col),
            ("price", "价格", price_col),
            ("revenue", "月销售额", revenue_col),
            ("days", "上架天数", days_col),
            ("rating", "评分", mapping.get("rating")),
            ("rating_count", "评分数", mapping.get("rating_count")),
            ("monthly_rating_count", "月新增评分数", mapping.get("monthly_rating_count")),
            ("review_rate", "留评率", mapping.get("review_rate")),
            ("fba_fee", "FBA($)", mapping.get("fba_fee")),
            ("margin", "毛利率", mapping.get("margin")),
        ]
        base_label_option_defs = [
            ("merchant_name", "商家名称", mapping.get("merchant_name")),
            ("name", "商品标题", mapping.get("title")),
            ("asin", "ASIN / 商品编码", asin_col),
            ("brand", "品牌", brand_col),
            ("delivery_method", "配送方式", mapping.get("delivery_method")),
            ("seller_location", "卖家所属地", mapping.get("seller_location")),
        ]
        label_option_defs = base_label_option_defs + [
            (item["key"], f"打标-{item['label']}", item["column"])
            for item in label_column_pairs
        ]
        def option_col_available(col):
            return bool(col) and col in df.columns

        field_options = {
            "numeric": [{"key": key, "label": label} for key, label, col in numeric_option_defs if option_col_available(col)],
            "label": [{"key": key, "label": label} for key, label, col in label_option_defs if option_col_available(col)],
            "extension": [{"key": item["column"], "label": item["label"]} for item in custom_dimensions],
        }

        # ── 价格带竞品分布 ────────────────────────────────────────────
        price_bands = []
        bands_def = [(0, 30, "$0–30"), (30, 60, "$30–60"), (60, 90, "$60–90"), (90, float('inf'), "$90+")]
        for lo, hi, label in bands_def:
            count = int(((df[price_col] >= lo) & (df[price_col] < hi)).sum())
            price_bands.append({"band": label, "count": count})
        # 标记竞品最少的价格带为机会点
        if price_bands:
            min_count = min(b["count"] for b in price_bands if b["count"] > 0) if any(b["count"] > 0 for b in price_bands) else 0
            for b in price_bands:
                b["is_opportunity"] = (b["count"] == min_count and b["count"] > 0)

        # ── 模块化商业分析板块 ────────────────────────────────────────
        def dim_rows(label):
            return standard_dims.get(label, []) or []

        def top_by(rows, key, reverse=True):
            valid = [r for r in rows if r.get(key) is not None]
            if not valid:
                return None
            return sorted(valid, key=lambda r: float(r.get(key) or 0), reverse=reverse)[0]

        def product_brief(product):
            if not product:
                return {}
            return {
                "asin": product.get("asin", ""),
                "name": product.get("name", ""),
                "brand": product.get("brand", ""),
                "merchant_name": product.get("merchant_name", ""),
                "sales": product.get("sales", 0),
                "revenue": product.get("revenue", 0),
                "price": product.get("price", 0),
                "rating": product.get("rating", 0),
                "image_url": product.get("display_image_url") or product.get("image_url") or product.get("embedded_image_url") or "",
                "tag_theme": product.get("tag_theme", ""),
                "tag_function": product.get("tag_function", ""),
                "tag_material": product.get("tag_material", ""),
                "tag_age": product.get("tag_age", ""),
                "tag_price_bucket": product.get("tag_price_bucket", ""),
            }

        def representative_product(filters):
            normalized_filters = [
                (field, str(value).strip())
                for field, value in filters
                if field and str(value).strip()
            ]
            if not normalized_filters:
                return {}
            first_field, first_value = normalized_filters[0]
            candidates = representative_index.get(first_field, {}).get(first_value, [])
            for field, value in normalized_filters[1:]:
                candidates = [
                    product for product in candidates
                    if str(product.get(field, "")).strip() == value
                ]
            if not candidates:
                return {}
            candidates = sorted(
                candidates,
                key=lambda p: (
                    1 if (p.get("display_image_url") or p.get("image_url") or p.get("embedded_image_url")) else 0,
                    float(p.get("sales") or 0),
                    float(p.get("revenue") or 0),
                ),
                reverse=True,
            )
            return product_brief(candidates[0])

        field_by_label = {
            "主题": "tag_theme",
            "功能": "tag_function",
            "材质": "tag_material",
            "年龄": "tag_age",
            "售价区间": "tag_price_bucket",
            "品牌占比": "brand",
        }

        def attach_representative(rows, dim_label):
            product_field = field_by_label.get(dim_label)
            if not product_field:
                return rows
            for row in rows:
                row["representative_product"] = representative_product([(product_field, row.get("name", ""))])
            return rows

        def mark_highlights(rows, highlight_rows):
            names = {str(r.get("name", "")) for r in highlight_rows}
            for row in rows:
                if str(row.get("name", "")) in names:
                    row["is_highlight"] = True
            return list(names)

        theme_rows = attach_representative(dim_rows("主题"), "主题")
        function_rows = attach_representative(dim_rows("功能"), "功能")
        material_rows = attach_representative(dim_rows("材质"), "材质")
        age_rows = attach_representative(dim_rows("年龄"), "年龄")
        price_rows = attach_representative(dim_rows("售价区间"), "售价区间")
        brand_rows = attach_representative(dim_rows("品牌占比")[:10], "品牌占比")
        standard_dims["品牌占比"] = brand_rows

        theme_opps = score_rows(
            theme_rows,
            rule_weights,
            6,
            rule_trim,
        )
        theme_highlights = mark_highlights(theme_rows, theme_opps)

        function_opps = score_rows(function_rows, rule_weights, 6, rule_trim)
        function_highlights = mark_highlights(function_rows, function_opps)

        price_opps = score_rows(
            price_rows,
            rule_weights,
            6,
            rule_trim,
        )
        price_sales_top = top_by(price_rows, "total_sales") or {}

        def insight_text(label, rows, highlight_rows=None):
            if not rows:
                return f"{label}字段暂无可用数据，建议先完成字段映射或打标。"
            sales_top = top_by(rows, "total_sales")
            highlight_top = (highlight_rows or [None])[0]
            text = []
            if sales_top:
                text.append(
                    f"销量贡献最高的是“{sales_top.get('name')}”，月销量 {int(sales_top.get('total_sales') or 0):,}，"
                    f"占比 {sales_top.get('sales_ratio', 0)}%。"
                )
            if highlight_top and highlight_top.get("name") != (sales_top or {}).get("name"):
                text.append(f"按当前规则重点关注“{highlight_top.get('name')}”。")
            return "".join(text) or f"{label}字段已完成聚合，可结合明细表继续判断机会。"

        source_col_by_label = {item["label"]: item["column"] for item in label_column_pairs}
        source_col_by_label["品牌占比"] = brand_col
        cross_module_defs = {
            "theme_price": {
                "fields": [source_col_by_label.get("主题"), source_col_by_label.get("售价区间")],
                "labels": ["主题", "售价区间"],
                "primary_field": "tag_theme",
                "secondary_field": "tag_price_bucket",
                "primary_names": theme_highlights,
            },
            "function_price": {
                "fields": [source_col_by_label.get("功能"), source_col_by_label.get("售价区间")],
                "labels": ["功能", "售价区间"],
                "primary_field": "tag_function",
                "secondary_field": "tag_price_bucket",
                "primary_names": list(dict.fromkeys(function_highlights + [str((top_by(function_rows, "total_sales") or {}).get("name", ""))])),
            },
            "material_price": {
                "fields": [source_col_by_label.get("材质"), source_col_by_label.get("售价区间")],
                "labels": ["材质", "售价区间"],
                "primary_field": "tag_material",
                "secondary_field": "tag_price_bucket",
                "primary_names": [str(r.get("name", "")) for r in material_rows[:8]],
            },
            "brand_layout": {
                "fields": [brand_col, source_col_by_label.get("售价区间"), source_col_by_label.get("功能")],
                "labels": ["品牌", "售价区间", "功能"],
                "primary_field": "brand",
                "secondary_field": "tag_price_bucket",
                "tertiary_field": "tag_function",
                "primary_names": [str(r.get("name", "")) for r in brand_rows],
            },
        }

        def build_cross_module(key, title, dim_label):
            spec = cross_module_defs[key]
            all_rows = aggregate_by_columns(spec["fields"])
            primary_names = [name for name in spec["primary_names"] if name]
            rows = all_rows
            summary_lookup = {str(r.get("name", "")): dict(r) for r in dim_rows(dim_label)}
            summary_rows = []
            for name in primary_names:
                if name in summary_lookup:
                    row = summary_lookup[name]
                else:
                    children = [r for r in rows if str(r.get("group_1", "")) == name]
                    if not children:
                        continue
                    asin_count = sum(int(r.get("asin_count") or 0) for r in children)
                    total_sales = sum(int(r.get("total_sales") or 0) for r in children)
                    row = {
                        "name": name,
                        "asin_count": asin_count,
                        "total_sales": total_sales,
                        "sales_ratio": round((total_sales / total_sales_all) * 100, 2) if total_sales_all else 0,
                        "avg_sales": round(total_sales / asin_count, 1) if asin_count else 0,
                        "total_revenue": round(sum(float(r.get("total_revenue") or 0) for r in children), 2),
                        "avg_price": round(sum(float(r.get("avg_price") or 0) for r in children) / len(children), 2) if children else 0,
                        "avg_days": round(sum(float(r.get("avg_days") or 0) for r in children) / len(children), 1) if children else 0,
                    }
                row["is_highlight"] = True
                row["representative_product"] = representative_product([(spec["primary_field"], name)])
                summary_rows.append(row)
            if not summary_rows:
                summary_rows = attach_representative(dim_rows(dim_label)[:10], dim_label)
            summary_rows = apply_rule_scores(summary_rows, rule_weights, rule_trim)
            for row in rows:
                filters = [(spec["primary_field"], row.get("group_1", ""))]
                if spec.get("secondary_field"):
                    filters.append((spec["secondary_field"], row.get("group_2", "")))
                if spec.get("tertiary_field"):
                    filters.append((spec["tertiary_field"], row.get("group_3", "")))
                row["parent_name"] = row.get("group_1", "")
                row["is_highlight"] = str(row.get("group_1", "")) in primary_names
                row["representative_product"] = representative_product(filters)
            rows = apply_rule_scores(rows, rule_weights, rule_trim)
            return {
                "title": title,
                "dimension": dim_label,
                "summary": insight_text(dim_label, summary_rows, summary_rows[:1]),
                "detail_rows": rows,
                "rows": rows,
                "group_fields": spec["labels"],
                "is_cross": True,
            }

        module_insights = {
            "theme_price": build_cross_module("theme_price", "主题 × 售价区间布局", "主题"),
            "function_price": build_cross_module("function_price", "功能 × 售价区间布局", "功能"),
            "material_price": build_cross_module("material_price", "材质 × 售价区间布局", "材质"),
            "brand_layout": build_cross_module("brand_layout", "品牌 × 售价区间 × 功能布局", "品牌占比"),
        }

        material_default = next((r for r in material_rows if "木" in str(r.get("name", ""))), None) or top_by(material_rows, "total_sales") or {}
        age_default = top_by(age_rows, "total_sales") or {}
        function_main = top_by(function_rows, "total_sales") or {}
        function_names = list(dict.fromkeys([str(r.get("name")) for r in function_opps if r.get("name")] + [str(function_main.get("name", ""))]))
        function_names = [name for name in function_names if name]
        if not function_names:
            function_names = ["核心功能组合"]

        def split_tag_values(value):
            parts = re.split(r"[、,，+/；;]+", str(value or ""))
            return [part.strip() for part in parts if part.strip()]

        def opportunity_functions(theme, price_pick, representative):
            candidates = []
            rep_functions = split_tag_values((representative or {}).get("tag_function", ""))
            candidates.extend(rep_functions)
            filters = [("tag_theme", theme.get("name", ""))]
            if price_pick and price_pick.get("name"):
                filters.append(("tag_price_bucket", price_pick.get("name", "")))
            matched_products = []
            for product in distribution_rows:
                matched = True
                for field, value in filters:
                    if value and str(product.get(field, "")).strip() != str(value).strip():
                        matched = False
                        break
                if matched:
                    matched_products.append(product)
            for product in sorted(matched_products, key=lambda p: (p.get("sales", 0), p.get("revenue", 0)), reverse=True):
                candidates.extend(split_tag_values(product.get("tag_function", "")))
            for name in function_names:
                candidates.extend(split_tag_values(name))
            unique = list(dict.fromkeys(candidates))
            return unique[:3] or ["核心功能组合"]

        price_candidates = list(price_opps)
        if price_sales_top and price_sales_top.get("name") not in {r.get("name") for r in price_candidates}:
            price_candidates.append(price_sales_top)
        if not price_candidates:
            price_candidates = price_rows[:3]

        opportunity_directions = []
        for idx, theme in enumerate(theme_opps[:6], start=1):
            price_pick = price_candidates[(idx - 1) % len(price_candidates)] if price_candidates else {}
            representative = theme.get("representative_product") or representative_product([("tag_theme", theme.get("name", ""))])
            functions_for_direction = opportunity_functions(theme, price_pick, representative)
            metrics = {
                "theme_sales": theme.get("total_sales", 0),
                "theme_asins": theme.get("asin_count", 0),
                "avg_sales": theme.get("avg_sales", 0),
                "avg_price": theme.get("avg_price", 0),
                "avg_days": theme.get("avg_days", 0),
                "price_score": price_pick.get("opportunity_score", 0),
            }
            opportunity_directions.append({
                "name": f"机会点{idx}",
                "theme": theme.get("name", ""),
                "material": material_default.get("name", ""),
                "price_bucket": price_pick.get("name", ""),
                "functions": functions_for_direction,
                "age": age_default.get("name", ""),
                "representative_product": representative,
                "metrics": metrics,
                "reason": (
                    f"{theme.get('name', '')}主题综合评分 {theme.get('opportunity_score', 0)}，"
                    f"建议结合“{price_pick.get('name', '')}”售价区间切入；该主题 ASIN {theme.get('asin_count', 0)} 个，"
                    f"平均月销量 {float(theme.get('avg_sales') or 0):,.1f}，均价 ${float(theme.get('avg_price') or 0):.2f}，"
                    f"平均上架 {float(theme.get('avg_days') or 0):.0f} 天。"
                )
            })

        return jsonify({
            "total_asins": len(df),
            "total_sales": int(total_sales_all),
            "total_revenue": round(total_revenue_all, 2),
            "dimensions": standard_dims,
            "recommendations": recommendations,
            "module_insights": module_insights,
            "module_order": list(module_insights.keys()),
            "weight_config": weight_config,
            "opportunity_directions": opportunity_directions,
            "market": market,
            "price_bands": price_bands,
            "visuals": {
                "bubbles": bubbles,
                "distribution_rows": distribution_rows,
                "hero_products": hero_products,
                "trend_points": trend_points,
                "field_options": field_options,
            }
        })

    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"分析数据失败: {str(e)}"}), 500


def export_excel_report_response():
    """将商业分析结果导出为包含维度聚合和多维透视的 Excel 汇总报告。"""
    try:
        import io
        import pandas as pd
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        data = request.json
        if not data:
            return jsonify({"error": "没有提供分析数据"}), 400

        # 准备 BytesIO
        output = io.BytesIO()

        def recommendation_rows(recs):
            rows = []
            for r in recs:
                rows.append({
                    "推荐维度": r.get("dimension", ""),
                    "细分类别": r.get("name", ""),
                    "蓝海机会评分": r.get("score", 0),
                    "入场推荐级别": r.get("rating", ""),
                    "在售产品数": r.get("asin_count", 0),
                    "月销量": r.get("total_sales", 0),
                    "平均售价": r.get("avg_price", 0),
                    "平均上架天数": r.get("avg_days", 0),
                    "商业分析评语": r.get("reason", "")
                })
            return rows

        def dimension_rows(dimensions):
            dim_map = {
                "功能": "功能聚合分析",
                "材质": "材质聚合分析",
                "主题": "主题聚合分析",
                "年龄": "年龄段聚合分析",
                "售价区间": "售价区间聚合分析",
                "品牌占比": "品牌竞争 Top 10"
            }
            rows = []
            ordered_dim_keys = list(dim_map.keys()) + [key for key in dimensions.keys() if key not in dim_map]
            for d_key in ordered_dim_keys:
                dim_list = dimensions.get(d_key, [])
                if not dim_list:
                    rows.append({
                        "分析模块": dim_map.get(d_key, f"{d_key}聚合分析"),
                        "类别/名称": f"缺少 '{d_key}' 标签维度",
                        "ASIN数量": "",
                        "月总销量": "",
                        "月销量占比(%)": "",
                        "平均销量": "",
                        "月总销售额": "",
                        "平均价格": "",
                        "平均上架天数": ""
                    })
                    continue
                for item in dim_list:
                    rows.append({
                        "分析模块": dim_map.get(d_key, f"{d_key}聚合分析"),
                        "类别/名称": item.get("name", ""),
                        "ASIN数量": item.get("asin_count", 0),
                        "月总销量": item.get("total_sales", 0),
                        "月销量占比(%)": item.get("sales_ratio", 0),
                        "平均销量": item.get("avg_sales", 0),
                        "月总销售额": item.get("total_revenue", 0),
                        "平均价格": item.get("avg_price", 0),
                        "平均上架天数": item.get("avg_days", 0)
                    })
            return rows

        # 使用 pandas.ExcelWriter 先写入 2 个集中 Sheet，后续用 openpyxl 追加多维透视 Sheet。
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            recs = data.get("recommendations", [])
            rec_rows = recommendation_rows(recs)
            pd.DataFrame(rec_rows or [{"说明": "暂无符合高潜力推荐标准的蓝海方向"}]).to_excel(
                writer, sheet_name="蓝海机会推荐", index=False
            )
            dim_rows = dimension_rows(data.get("dimensions", {}) or {})
            pd.DataFrame(dim_rows or [{"说明": "暂无单维聚合分析数据"}]).to_excel(
                writer, sheet_name="大盘与单维分析", index=False
            )

        # 调整 openpyxl 样式，使其看起来非常高端
        output.seek(0)
        wb = openpyxl.load_workbook(output)

        # 字体和填充色定义
        font_header = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        fill_header = PatternFill(start_color="1A1A1A", end_color="1A1A1A", fill_type="solid") # 高级哑光黑
        font_data = Font(name="Segoe UI", size=10)
        align_left = Alignment(horizontal="left", vertical="center")
        align_right = Alignment(horizontal="right", vertical="center")
        align_center = Alignment(horizontal="center", vertical="center")
        border_thin = Border(
            left=Side(style='thin', color='E0E0E0'),
            right=Side(style='thin', color='E0E0E0'),
            top=Side(style='thin', color='E0E0E0'),
            bottom=Side(style='thin', color='E0E0E0')
        )
        fill_pivot_header = PatternFill(start_color="D9EAF7", end_color="D9EAF7", fill_type="solid")
        fill_pivot_subtotal = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")

        def numeric_value(row, key):
            try:
                return round(float(row.get(key) or 0), 2)
            except Exception:
                return 0

        def build_subtotal(rows):
            asin_count = sum(numeric_value(row, "asin_count") for row in rows)
            total_sales = sum(numeric_value(row, "total_sales") for row in rows)
            total_revenue = sum(numeric_value(row, "total_revenue") for row in rows)
            return {
                "asin_count": asin_count,
                "total_sales": total_sales,
                "avg_sales": round(total_sales / asin_count, 2) if asin_count else 0,
                "sales_ratio": round(sum(numeric_value(row, "sales_ratio") for row in rows), 2),
                "total_revenue": total_revenue,
                "avg_price": round(
                    sum(numeric_value(row, "avg_price") * max(numeric_value(row, "asin_count"), 1) for row in rows)
                    / max(sum(max(numeric_value(row, "asin_count"), 1) for row in rows), 1),
                    2,
                ),
                "avg_days": round(
                    sum(numeric_value(row, "avg_days") * max(numeric_value(row, "asin_count"), 1) for row in rows)
                    / max(sum(max(numeric_value(row, "asin_count"), 1) for row in rows), 1),
                    1,
                ),
                "opportunity_score": round(
                    sum(numeric_value(row, "opportunity_score") for row in rows) / max(len(rows), 1),
                    1,
                ),
                "_is_subtotal": True,
            }

        def row_group_value(row, index):
            return str(row.get(f"group_{index}", "") or "-").strip() or "-"

        def module_group_fields(module):
            fields = [str(field) for field in (module.get("group_fields") or []) if str(field).strip()]
            if fields:
                return fields[:3]
            title = str(module.get("title") or "")
            inferred = [part.strip() for part in title.replace("布局", "").split("×") if part.strip()]
            return inferred[:3] or ["分组"]

        def pivot_columns(detail_rows, group_depth):
            sorted_rows = sorted(
                detail_rows,
                key=lambda row: tuple(row_group_value(row, idx) for idx in range(1, group_depth + 1)),
            )
            if group_depth < 2:
                return sorted_rows
            columns = []
            current_primary = None
            group_rows = []
            for row in sorted_rows:
                primary = row_group_value(row, 1)
                if current_primary is not None and primary != current_primary:
                    subtotal = build_subtotal(group_rows)
                    subtotal["group_1"] = current_primary
                    subtotal[f"group_{group_depth}"] = f"{current_primary} 汇总"
                    columns.append(subtotal)
                    group_rows = []
                current_primary = primary
                columns.append(row)
                group_rows.append(row)
            if group_rows:
                subtotal = build_subtotal(group_rows)
                subtotal["group_1"] = current_primary
                subtotal[f"group_{group_depth}"] = f"{current_primary} 汇总"
                columns.append(subtotal)
            return columns

        pivot_sheet_names_written = set()

        def write_module_pivot_block(ws, module_key, module, start_row):
            detail_rows = module.get("detail_rows") or module.get("rows") or []
            if not detail_rows:
                return start_row
            group_fields = module_group_fields(module)
            group_depth = min(max(len(group_fields), 1), 3)
            columns = pivot_columns(detail_rows, group_depth)
            ws.sheet_view.showGridLines = True
            title = module.get("title") or module_key
            ws.cell(start_row, 1, title)
            ws.cell(start_row, 1).font = Font(name="Segoe UI", size=12, bold=True, color="FFFFFF")
            ws.cell(start_row, 1).fill = fill_header
            ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=max(len(columns) + 1, 2))
            field_row = start_row + 1
            for idx, label in enumerate(group_fields, start=1):
                ws.cell(field_row, idx + 1, label)
            for col_idx, row in enumerate(columns, start=2):
                for depth in range(1, group_depth + 1):
                    header_row = field_row + depth
                    if depth == group_depth:
                        value = row.get(f"group_{depth}", "") if not row.get("_is_subtotal") else row.get(f"group_{depth}", "")
                    else:
                        value = row.get(f"group_{depth}", "")
                    ws.cell(header_row, col_idx, value or "-")
            value_header_row = field_row + group_depth
            ws.cell(value_header_row, 1, "值")
            metric_rows = [
                ("ASIN数量", "asin_count", "#,##0"),
                ("月总销量", "total_sales", "#,##0"),
                ("平均月销量", "avg_sales", "#,##0.0"),
                ("月销量占比", "sales_ratio", "0.00\"%\""),
                ("月销售额($)", "total_revenue", "$#,##0.00"),
                ("平均价格($)", "avg_price", "$#,##0.00"),
                ("平均上架天数", "avg_days", "#,##0.0"),
                ("机会分", "opportunity_score", "0.0"),
            ]
            for row_offset, (label, key, number_format) in enumerate(metric_rows, start=1):
                excel_row = value_header_row + row_offset
                ws.cell(excel_row, 1, label)
                for col_idx, data_row in enumerate(columns, start=2):
                    cell = ws.cell(excel_row, col_idx, numeric_value(data_row, key))
                    cell.number_format = number_format
            max_row = value_header_row + len(metric_rows)
            max_col = len(columns) + 1
            for row_idx in range(start_row, max_row + 1):
                for col_idx in range(1, max_col + 1):
                    cell = ws.cell(row_idx, col_idx)
                    cell.border = border_thin
                    cell.font = font_data
                    cell.alignment = align_center if row_idx <= value_header_row else align_right
                    if row_idx == start_row:
                        cell.fill = fill_header
                        cell.font = Font(name="Segoe UI", size=12, bold=True, color="FFFFFF")
                        cell.alignment = align_left
                    elif row_idx <= value_header_row:
                        cell.fill = fill_pivot_header
                        cell.font = Font(name="Segoe UI", size=10, bold=True, color="000000")
                    if col_idx == 1:
                        cell.alignment = align_center
                        if row_idx > value_header_row:
                            cell.font = Font(name="Segoe UI", size=10, bold=True, color="000000")
            for col_idx, data_row in enumerate(columns, start=2):
                if data_row.get("_is_subtotal"):
                    for row_idx in range(field_row, max_row + 1):
                        ws.cell(row_idx, col_idx).fill = fill_pivot_subtotal
            if start_row == 1:
                ws.freeze_panes = ws.cell(value_header_row + 1, 2).coordinate
            ws.column_dimensions["A"].width = 16
            for col_idx in range(2, max_col + 1):
                ws.column_dimensions[get_column_letter(col_idx)].width = 15
            pivot_sheet_names_written.add(ws.title)
            return max_row + 3

        module_insights = data.get("module_insights", {}) or {}
        default_module_order = ["theme_price", "function_price", "material_price", "brand_layout"]
        module_order = data.get("module_order") or default_module_order
        ordered_module_keys = [
            key for key in module_order if key in module_insights
        ] + [
            key for key in module_insights.keys() if key not in module_order
        ]
        pivot_ws = None
        next_pivot_row = 1
        for module_key in ordered_module_keys:
            module = module_insights.get(module_key) or {}
            detail_rows = module.get("detail_rows") or module.get("rows") or []
            if not detail_rows:
                continue
            if pivot_ws is None:
                pivot_ws = wb.create_sheet("多维规则透视")
            next_pivot_row = write_module_pivot_block(pivot_ws, module_key, module, next_pivot_row)

        if pivot_ws is None:
            pivot_ws = wb.create_sheet("多维规则透视")
            pivot_ws.cell(1, 1, "暂无多维规则透视数据")
            pivot_sheet_names_written.add(pivot_ws.title)

        for ws in wb.worksheets:
            if ws.title in pivot_sheet_names_written:
                continue
            # 开启网格线显示
            ws.views.sheetView[0].showGridLines = True
            
            # 遍历单元格，应用样式
            for row_idx, row in enumerate(ws.iter_rows(), 1):
                is_header = (row_idx == 1)
                for col_idx, cell in enumerate(row, 1):
                    if is_header:
                        cell.font = font_header
                        cell.fill = fill_header
                        cell.alignment = align_center
                    else:
                        cell.font = font_data
                        cell.border = border_thin
                        
                        # 根据数据类型对齐
                        if isinstance(cell.value, (int, float)):
                            cell.alignment = align_right
                            # 格式化数字
                            col_header = str(ws.cell(1, col_idx).value)
                            if "销售额" in col_header or "价格" in col_header or "售价" in col_header:
                                cell.number_format = "$#,##0.00"
                            elif "占比" in col_header:
                                cell.number_format = "0.00\"%\""
                            else:
                                cell.number_format = "#,##0"
                        else:
                            if cell.value and (str(cell.value).startswith("⭐") or "极" in str(cell.value) or "优" in str(cell.value)):
                                cell.alignment = align_center
                            else:
                                cell.alignment = align_left

            # 自动适应列宽
            for col in ws.columns:
                max_len = 0
                col_letter = get_column_letter(col[0].column)
                for cell in col:
                    if cell.value:
                        val_str = str(cell.value)
                        # 中文汉字算双宽度
                        utf8_len = len(val_str.encode('utf-8'))
                        cell_len = len(val_str) + (utf8_len - len(val_str)) // 2
                        max_len = max(max_len, cell_len)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

        # 重新写入 BytesIO
        final_output = io.BytesIO()
        wb.save(final_output)
        final_output.seek(0)

        return Response(
            final_output.getvalue(),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-disposition": "attachment; filename=Amazon_BI_Analysis_Report.xlsx"}
        )
    except Exception as e:
        return jsonify({"error": f"导出失败: {str(e)}"}), 500


def export_html_report_response():
    """导出可离线打开的交互式 HTML 商业分析报告。"""
    try:
        import json
        from datetime import datetime

        data = request.json
        if not data:
            return jsonify({"error": "没有提供分析数据"}), 400
        payload_data = _strip_confidence_fields(data)
        payload = json.dumps(payload_data, ensure_ascii=False).replace("</", "<\\/")
        generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        html_doc = _build_interactive_html_report(payload, generated_at)
        return Response(
            html_doc,
            content_type="text/html; charset=utf-8",
            headers={"Content-disposition": "attachment; filename=Amazon_BI_Interactive_Report.html"},
        )
    except Exception as e:
        return jsonify({"error": f"导出 HTML 失败: {str(e)}"}), 500


def _build_interactive_html_report(payload_json: str, generated_at: str) -> str:
    """Build a self-contained report with linked controls and charts."""
    from flask import render_template

    return render_template(
        "export_analysis.html",
        payload_json=payload_json,
        generated_at=generated_at,
    )


def _strip_confidence_fields(value):
    """Remove confidence fields from exported HTML payload."""
    if isinstance(value, list):
        return [_strip_confidence_fields(item) for item in value]
    if isinstance(value, dict):
        blocked = {"confidence", "confidence_score", "confidence_level", "confidence_text", "confidence_rule"}
        return {
            key: _strip_confidence_fields(item)
            for key, item in value.items()
            if key not in blocked
        }
    if isinstance(value, str):
        return re.sub(r"^百分位贡献[:：]\s*", "", value)
    return value
