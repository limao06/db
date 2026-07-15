"""PostgreSQL connection and SQL execution helpers."""

def build_postgres_conninfo(db_config: dict) -> str:
    """构造 psycopg 连接字符串。"""
    host = str(db_config.get("host", "")).strip()
    port = str(db_config.get("port", "5432")).strip() or "5432"
    database = str(db_config.get("database", "")).strip()
    user = str(db_config.get("user", "")).strip()
    password = str(db_config.get("password", ""))
    sslmode = str(db_config.get("sslmode", "prefer")).strip() or "prefer"

    if not host or not database or not user:
        raise ValueError("请填写 host、database、user")

    parts = [
        f"host={host}",
        f"port={port}",
        f"dbname={database}",
        f"user={user}",
        f"sslmode={sslmode}",
        "connect_timeout=10",
    ]
    if password:
        escaped = password.replace("\\", "\\\\").replace("'", "\\'")
        parts.append(f"password='{escaped}'")
    return " ".join(parts)

def is_readonly_sql(sql: str) -> bool:
    stripped = sql.strip().lstrip("(").strip().lower()
    return stripped.startswith(("select", "with", "show", "explain"))

def execute_postgres_sql(db_config: dict, sql: str, max_rows: int = 500):
    """执行 PostgreSQL SQL，返回列名与数据行。"""
    if not sql or not sql.strip():
        raise ValueError("SQL 不能为空")
    try:
        import psycopg
        from psycopg.rows import dict_row
    except Exception as e:
        raise RuntimeError("缺少 PostgreSQL 依赖，请先安装 requirements.txt 中的 psycopg[binary]") from e

    conninfo = build_postgres_conninfo(db_config)
    with psycopg.connect(conninfo, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description:
                rows = cur.fetchmany(max_rows)
                columns = [desc.name for desc in cur.description]
                return {
                    "columns": columns,
                    "rows": [dict(row) for row in rows],
                    "row_count": len(rows),
                    "has_result": True,
                    "status": cur.statusmessage,
                }
            conn.commit()
            return {
                "columns": [],
                "rows": [],
                "row_count": cur.rowcount,
                "has_result": False,
                "status": cur.statusmessage,
            }
