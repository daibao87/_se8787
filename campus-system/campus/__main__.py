"""python -m campus：第一次執行會自動建立資料庫與示範資料，然後啟動網站。"""

import argparse
import os

from . import create_app, db
from .seed import seed


def main():
    parser = argparse.ArgumentParser(prog="python -m campus")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--reset", action="store_true", help="刪除現有資料，重新建立示範資料")
    args = parser.parse_args()

    app = create_app()
    path = app.config["DATABASE"]
    if args.reset and os.path.exists(path):
        os.remove(path)
    if not os.path.exists(path):
        with app.app_context():
            db.create_tables()
            seed()
        print("已建立示範資料。")
    print(f"請用瀏覽器開啟 http://127.0.0.1:{args.port}")
    app.run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
