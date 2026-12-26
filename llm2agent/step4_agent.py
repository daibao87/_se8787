"""第 4 步：把第 3 步放進迴圈，就是 Agent。
要看懂的事：下一步做什麼由模型決定，不是我們寫死的。"""
import json
from llm import chat
from tools import TOOLS


def agent(task):
    messages = [{"role": "system", "content": "你是會使用工具完成任務的助理。完成後用一句話回報。"},
                {"role": "user", "content": task}]
    specs = [spec for _, spec in TOOLS.values()]
    while True:
        reply = chat(messages, specs)
        messages.append(reply)
        if not reply.get("tool_calls"):          # 不再要求工具 = 做完了
            return reply["content"]
        for call in reply["tool_calls"]:
            name = call["function"]["name"]
            args = json.loads(call["function"]["arguments"])
            result = TOOLS[name][0](**args)
            print(f"  [工具] {name}({args}) -> {result!r}")
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})


if __name__ == "__main__":
    print(agent("讀 scores.csv，算出平均分數，把結果寫到 report.txt"))
    # 實驗：把 scores.csv 改成 score.csv（少一個 s）再跑一次，程式會當掉。第 5 步解決它。
