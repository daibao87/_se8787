"""統計每個 worker 容器的產量，以及多個容器合作帶來的加速。"""

import platform
import socket
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

# 連線資訊來自 PGHOST 等環境變數；check 會在借出前確認連線還活著，db 重啟後能自動恢復
pool = ConnectionPool(
    min_size=1, max_size=4, timeout=3, open=False, check=ConnectionPool.check_connection, kwargs={"row_factory": dict_row}
)


@asynccontextmanager
async def lifespan(_app):
    pool.open()
    yield
    pool.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(PoolTimeout)
@app.exception_handler(psycopg.Error)
def database_down(_request: Request, error: Exception):
    print(f"資料庫錯誤：{error!r}")
    return JSONResponse({"error": "資料庫暫時無法使用"}, status_code=503)


@app.get("/stats/health")
def health():
    return {"service": "stats", "version": platform.python_version(), "host": socket.gethostname()}


@app.get("/stats/workers")
def workers():
    """alive：5 秒內有回報。已停止的容器只列出最近 2 分鐘內的。"""
    with pool.connection() as connection:
        return connection.execute(
            """
            SELECT w.name, w.seen_at > now() - interval '5 seconds' AS alive,
                   count(t.n)::int AS tiles, round(avg(t.ms)::numeric, 1)::float AS avg_ms
            FROM workers w LEFT JOIN tiles t ON t.worker = w.name AND t.done_at IS NOT NULL
            WHERE w.seen_at > now() - interval '2 minutes'
            GROUP BY w.name ORDER BY alive DESC, w.started_at, w.name
            """
        ).fetchall()


@app.get("/stats/renders")
def renders():
    """speedup = 所有圖塊的計算時間總和 ÷ 實際等待時間，約等於同時在工作的容器數。"""
    with pool.connection() as connection:
        rows = connection.execute(
            """
            SELECT r.id::int, r.max_iter, count(DISTINCT t.worker)::int AS workers,
                   extract(epoch FROM r.finished_at - r.created_at)::float AS seconds,
                   sum(t.ms)::float / 1000 AS work_seconds,
                   (sum(t.attempts) - count(*))::int AS retried
            FROM renders r JOIN tiles t ON t.render_id = r.id
            WHERE r.finished_at IS NOT NULL
            GROUP BY r.id ORDER BY r.id DESC LIMIT 8
            """
        ).fetchall()
    for row in rows:
        row["speedup"] = round(row["work_seconds"] / row["seconds"], 2) if row["seconds"] else None
    return rows
