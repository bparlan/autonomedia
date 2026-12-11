# src/autonomedia/database/__init__.py
# Compatibility package: re-exports the real DB layer at src/database/.
# ponytail: shim only, single source of truth is src/database/.
from src.database.client import DatabaseClient
from src.database.schema import INIT_SCHEMA

__all__ = ["DatabaseClient", "INIT_SCHEMA"]
