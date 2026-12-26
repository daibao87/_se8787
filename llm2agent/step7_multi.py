"""第 7 步：多 Agent。子 Agent 也只是一個工具，這個工具裡面剛好又跑了一個迴圈。
要看懂的事：好處是 context 隔離，主 Agent 只收到結論，看不到子 Agent 的過程。"""
from step5_safe import SYSTEM, run
from tools import TOOLS, schema

READ_ONLY = {k: TOOLS[k] for k in ("list_files", "read_file", "calculate")}


def delegate(task):
    """每次都用全新的 messages，而且只給唯讀工具，也不給 delegate（避免無限遞迴）。"""
    return run([{"role": "system", "content": SYSTEM},
                {"role": "user", "content": task}], READ_ONLY, tag="  [子]")


MAIN = {"delegate": (delegate, schema(
            "delegate", "把一件獨立的小任務交給助手，只會收到結論。助手看不到這裡的對話",
            task="完整的任務說明，要包含檔名")),
        "write_file": TOOLS["write_file"]}

if __name__ == "__main__":
    print(run([{"role": "system", "content": SYSTEM + "請把每個檔案分別委派出去。"},
               {"role": "user", "content":
                "分別算出 class_a.csv 和 class_b.csv 的平均分數，把比較結果寫到 compare.txt"}], MAIN))
