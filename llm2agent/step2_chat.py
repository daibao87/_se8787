"""第 2 步：聊天機器人 = API + 一個 list。
要看懂的事：「記得」是假象，是我們每次都把全部歷史重送一遍。"""
from llm import chat

messages = [{"role": "system", "content": "你是友善的助教，用繁體中文簡短回答。"}]

while True:
    try:
        text = input("你> ").strip()
    except EOFError:
        break
    if text in ("", "exit"):
        break
    messages.append({"role": "user", "content": text})
    reply = chat(messages)               # 改成 chat(messages[-1:])，它就失憶了
    messages.append(reply)
    print("AI>", reply["content"])
