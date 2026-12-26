"""第 1 步：呼叫一次 LLM API。
要看懂的事：送出一串 messages，拿回一則 message。API 不記得上一次呼叫。"""
from llm import chat

a = chat([{"role": "user", "content": "你好，我叫小明"}])
print("第一次呼叫：", a["content"])

b = chat([{"role": "user", "content": "我叫什麼名字？"}])
print("第二次呼叫：", b["content"])      # 它不知道，因為這次沒有把上一句送過去
