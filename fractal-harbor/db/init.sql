-- 只有在資料庫第一次建立（pgdata 是空的）時才會執行

CREATE TABLE renders (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cx          DOUBLE PRECISION NOT NULL,
    cy          DOUBLE PRECISION NOT NULL,
    width       DOUBLE PRECISION NOT NULL,
    max_iter    INTEGER NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

-- 每張圖 8 x 8 = 64 塊。這張表同時就是工作佇列
CREATE TABLE tiles (
    render_id  BIGINT NOT NULL REFERENCES renders(id) ON DELETE CASCADE,
    n          INTEGER NOT NULL CHECK (n BETWEEN 0 AND 63),
    worker     TEXT,
    attempts   INTEGER NOT NULL DEFAULT 0,
    claimed_at TIMESTAMPTZ,
    done_at    TIMESTAMPTZ,
    ms         DOUBLE PRECISION,
    pixels     BYTEA,
    PRIMARY KEY (render_id, n)
);
CREATE INDEX tiles_waiting ON tiles (render_id, n) WHERE done_at IS NULL;

-- 名稱就是容器 ID，與 docker ps 看到的相同
CREATE TABLE workers (
    name       TEXT PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    seen_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
