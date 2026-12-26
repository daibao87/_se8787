"""第 3 步：工具呼叫，把四個動作拆開來看，還沒有迴圈。
要看懂的事：模型沒有執行任何東西，它只輸出「我想呼叫誰、參數是什麼」。"""
import json
from llm import chat, show
from tools import TOOLS

func, spec = TOOLS["calculate"]
messages = [{"role": "user", "content": "1234 * 5678 是多少？"}]

# 1. 把問題和工具說明書一起送出
reply = chat(messages, tools=[spec])
show("1. 模型的回覆", reply)

if not reply.get("tool_calls"):
    raise SystemExit("模型這次選擇直接回答，沒有用工具。再跑一次，或換個模型試試。")

# 2. 我們的程式負責真正執行
messages.append(reply)                   # 模型的請求也要原封不動放進歷史
for call in reply["tool_calls"]:
    args = json.loads(call["function"]["arguments"])   # 注意：參數是 JSON「字串」
    result = func(**args)
    print(f"--- 2. 程式執行 calculate({args}) = {result}")
    # 3. 把結果放回歷史，用 tool_call_id 對應是哪一次請求
    messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})

# 4. 再呼叫一次，模型看到結果後回答
print("--- 4. 最後回答：", chat(messages, tools=[spec])["content"])
