import csv
import sqlite3
from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("My MCP Server")

BASE_DIR = Path(__file__).parent
CSV_DIR = BASE_DIR / "ancol_csv"
DB_PATH = BASE_DIR / "ancol.db"

TABLES = {
    "categories": "Categories.csv",
    "customers": "Customers.csv",
    "geolocation": "Geolocation.csv",
    "order_items": "Order Items.csv",
    "order_payments": "Order Payments.csv",
    "orders": "Orders.csv",
    "products": "Products.csv",
    "reviews": "Reviews.csv",
    "sellers": "Sellers.csv",
}


def _build_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        for table, filename in TABLES.items():
            with open(CSV_DIR / filename, newline="", encoding="utf-8-sig") as f:
                reader = csv.reader(f)
                columns = next(reader)
                col_list = ", ".join(f'"{c}"' for c in columns)
                placeholders = ", ".join("?" for _ in columns)
                conn.execute(f'CREATE TABLE "{table}" ({col_list})')
                conn.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', reader)
        conn.commit()
    finally:
        conn.close()


if not DB_PATH.exists():
    _build_db()


def _read_only_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"


@mcp.tool
def list_tables() -> dict[str, list[str]]:
    """List available tables and their columns."""
    conn = _read_only_connection()
    try:
        result = {}
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            result[table] = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
        return result
    finally:
        conn.close()


@mcp.tool
def query_table(table: str, filters: dict[str, str] | None = None, limit: int = 20) -> list[dict[str, object]]:
    """
    Return rows from a table, optionally filtered by exact column values.

    table: one of the names returned by list_tables().
    filters: e.g. {"order_status": "delivered"} — matched case-insensitively.
    limit: max rows to return (default 20).
    """
    if table not in TABLES:
        raise ValueError(f"Unknown table '{table}'. Available: {sorted(TABLES)}")

    filters = filters or {}
    where = " AND ".join(f'LOWER("{col}") = LOWER(?)' for col in filters)
    sql = f'SELECT * FROM "{table}"'
    if where:
        sql += f" WHERE {where}"
    sql += " LIMIT ?"

    conn = _read_only_connection()
    try:
        rows = conn.execute(sql, [*filters.values(), limit]).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


@mcp.tool
def run_sql_query(sql: str, limit: int = 50) -> list[dict[str, object]]:
    """
    Run a read-only SQL query across the tables from list_tables() — supports
    joins, GROUP BY, SUM/AVG/COUNT/MIN/MAX, ORDER BY, etc. Only SELECT (or
    WITH ... SELECT) statements are allowed; the underlying connection is
    opened read-only so writes are rejected regardless. Numeric-looking
    columns are stored as text — use CAST(col AS REAL) for arithmetic.
    Results are capped at `limit` rows.
    """
    stripped = sql.strip().rstrip(";")
    first_word = stripped.split(None, 1)[0].lower() if stripped else ""
    if first_word not in ("select", "with"):
        raise ValueError("Only SELECT (or WITH ... SELECT) statements are allowed.")

    conn = _read_only_connection()
    try:
        rows = conn.execute(stripped).fetchmany(limit)
        return [dict(row) for row in rows]
    finally:
        conn.close()


if __name__ == "__main__":
    mcp.run()
