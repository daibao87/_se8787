"""第 6 步：記憶。短期記憶是 messages，長期記憶是硬碟上的檔案。
要看懂的事：模型本身沒有變，記憶只是「決定要把哪些文字放進 messages」。
跑兩次：第一次說「我叫小明」後離開，第二次問「我叫什麼名字？」"""
from pathlib import Path
from llm import chat
from step5_safe import SYSTEM, run
from tools import TOOLS, schema

MEMORY = Path(__file__).parent / "memory.md"
LIMIT = 6000        # 歷史超過這麼多字就壓縮（正式系統會數 token，這裡用字數示意）
KEEP = 2            # 壓縮時保留最近幾輪原文


def remember(fact):
    with MEMORY.open("a", encoding="utf-8") as f:
        f.write(f"- {fact}\n")
    return "已記住"


TOOLS6 = {**TOOLS, "remember": (remember, schema(
    "remember", "把值得長期記住的使用者資訊存起來，下次對話仍看得到",
    fact="一句話，例如：使用者叫小明"))}


def system_prompt():
    facts = MEMORY.read_text(encoding="utf-8") if MEMORY.exists() else "（還沒有）"
    return f"{SYSTEM}\n\n你對使用者的長期記憶：\n{facts}"


def compact(messages, limit=LIMIT):
    """太長時，把舊對話換成一段摘要。只在 user 訊息處切開，
    否則 tool 結果會和它的 tool_calls 分家，API 會拒收。"""
    if sum(len(str(m)) for m in messages) <= limit:
        return
    users = [i for i, m in enumerate(messages) if m["role"] == "user"]
    if len(users) <= KEEP:
        return
    cut = users[-KEEP]
    old = "\n".join(f"{m['role']}: {m.get('content') or m.get('tool_calls')}"
                    for m in messages[1:cut])
    summary = chat([{"role": "user", "content":
                     "請把以下對話濃縮成摘要，保留人名、決定與未完成事項：\n" + old}])["content"]
    messages[1:cut] = [{"role": "user", "content": "先前對話的摘要：" + summary},
                       {"role": "assistant", "content": "好，我接著這個進度繼續。"}]
    print("  [壓縮] 舊對話已換成摘要")


if __name__ == "__main__":
    messages = [{"role": "system", "content": system_prompt()}]
    while True:
        try:
            text = input("你> ").strip()
        except EOFError:
            break
        if text in ("", "exit"):
            break
        compact(messages)
        messages.append({"role": "user", "content": text})
        print("AI>", run(messages, TOOLS6))
