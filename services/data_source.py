"""Data source abstraction for Excel and future database-backed analysis."""

import os
from pathlib import Path
from abc import ABC, abstractmethod

import pandas as pd

from core.config import BASE_DIR, OUTPUT_DIR, UPLOAD_DIR

class DataSource(ABC):
    """数据源抽象基类 — 后续可切换为数据库实现。"""

    @abstractmethod
    def load_dataframe(self, identifier: str) -> "pd.DataFrame":
        """根据标识符加载数据，返回 pandas DataFrame。
        identifier 可以是文件名（Excel模式）或数据库查询ID（DB模式）。
        """
        ...

    @abstractmethod
    def list_available(self) -> list:
        """列出所有可用的数据集标识符。"""
        ...

class ExcelDataSource(DataSource):
    """从本地 Excel 文件加载数据。"""

    def __init__(self, *dirs):
        self.search_dirs = [Path(d).resolve() for d in dirs]

    def _find_file(self, filename):
        requested = Path(str(filename or ""))
        if not requested.name or requested.is_absolute() or requested.name != str(filename):
            return None
        for directory in self.search_dirs:
            path = (directory / requested.name).resolve()
            if directory == path or directory not in path.parents:
                continue
            if path.exists() and path.is_file():
                return str(path)
        return None

    def load_dataframe(self, identifier: str):
        import pandas as pd
        filepath = self._find_file(identifier)
        if not filepath:
            raise FileNotFoundError(f"找不到指定的数据文件: {identifier}")
        return pd.read_excel(filepath)

    def list_available(self) -> list:
        files = []
        for d in self.search_dirs:
            if os.path.isdir(d):
                files.extend([f for f in os.listdir(d) if f.endswith(('.xlsx', '.xls'))])
        return sorted(set(files))

class DatabaseDataSource(DataSource):
    """数据库数据源（预留接口，尚未实现）。
    
    后续实现时需要：
    1. 在 config.json 中配置 db_connection_string
    2. 实现 load_dataframe：执行 SQL 查询并转换为 DataFrame
    3. 实现 list_available：查询数据库中可用的数据表/视图
    
    示例接入点:
        db_source = DatabaseDataSource(
            connection_string="mysql+pymysql://user:pass@host:3306/dbname",
            table_name="amazon_products"
        )
    """

    def __init__(self, connection_string: str = "", table_name: str = ""):
        self.connection_string = connection_string
        self.table_name = table_name
        # TODO: 后续可使用 SQLAlchemy 创建 engine
        # from sqlalchemy import create_engine
        # self.engine = create_engine(connection_string)

    def load_dataframe(self, identifier: str):
        raise NotImplementedError(
            "数据库数据源尚未实现。请在 config.json 中配置数据库连接后，"
            "实现此方法以从数据库表中读取商品数据。"
        )

    def list_available(self) -> list:
        raise NotImplementedError("数据库数据源尚未实现。")

# Current data source. Replacing this instance is enough for future database-backed analysis.
data_source = ExcelDataSource(OUTPUT_DIR, UPLOAD_DIR, BASE_DIR)
