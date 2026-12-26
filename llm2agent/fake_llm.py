"""fake_llm.py：照劇本演出的假模型，輸入輸出格式與真的 API 相同。
它只認得這套教材的範例問題。用途是不花錢、結果固定地看懂流程；它沒有任何智慧。
第一次讀可以跳過這個檔案。"""
import difflib
import json
import re


def respond(body):
    out = decide(body["messages"], {t["function"]["name"] for t in body.get("tools", [])})
    if isinstance(out, str):
        msg = {"role": "assistant", "content": out}
    else:
        n = len(body["messages"])
        msg = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{n}_{i}", "type": "function",
             "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
            for i, (name, args) in enumerate(out)]}
    return {"choices": [{"index": 0, "message": msg,
                         "finish_reason": "stop" if isinstance(out, str) else "tool_calls"}]}


def decide(messages, tools):
    last = max(i for i, m in enumerate(messages) if m["role"] == "user")
    user = messages[last]["content"]
    # 這一輪已經做過的事：[(工具名, 參數, 結果)]
    results = {m["tool_call_id"]: m["content"] for m in messages[last:] if m["role"] == "tool"}
    done = [(c["function"]["name"], json.loads(c["function"]["arguments"]), results.get(c["id"], ""))
            for m in messages[last:] for c in m.get("tool_calls") or []]
    everything = "\n".join(str(m.get("content") or "") for m in messages)

    if user.startswith("請把以下對話濃縮"):
        name = find_name(user)
        return f"使用者叫{name}。" if name else "先前聊了一些事，沒有未完成事項。"
    if "我叫什麼" in user:
        name = find_name(everything)
        return f"你叫{name}。" if name else "我不知道，你還沒告訴我你的名字。"
    if find_name(user):
        name = find_name(user)
        if "remember" in tools and not done:
            return [("remember", {"fact": f"使用者叫{name}"})]
        return f"你好，{name}！"
    if "delegate" in tools:
        return play_delegate(user, done)
    if "平均" in user and "read_file" in tools:
        return play_average(user, done, tools)
    m = re.search(r"\d[\d\s+\-*/().]*[+\-*/][\d\s+\-*/().]*\d", user)
    if m and "calculate" in tools:
        return f"答案是 {done[-1][2]}。" if done else [("calculate", {"expression": m.group()})]
    return "（假模型）我只會演教材裡的範例。想自由發問，請設定 LLM=ollama 或 LLM=gemini。"


def find_name(text):
    m = re.search(r"(?:我叫|使用者叫)\s*(?!什麼)([^\s，。！？,.!?]{1,8})", text)
    return m and m.group(1)


def play_average(user, done, tools):
    want = re.search(r"[\w]+\.csv", user, re.A)
    reads = [d for d in done if d[0] == "read_file"]
    good = [d for d in reads if not d[2].startswith("錯誤")]
    if not good:
        listed = [d for d in done if d[0] == "list_files"]
        if not listed:
            return [("read_file", {"path": want.group()})] if want and not reads else [("list_files", {})]
        csvs = [f for f in listed[-1][2].split() if f.endswith(".csv")]
        best = difflib.get_close_matches(want.group() if want else "", csvs, 1, 0.5)
        if not best or len(reads) > 1:
            return "找不到要讀的檔案，任務沒有完成。"
        return [("read_file", {"path": best[0]})]
    path, nums = good[-1][1]["path"], re.findall(r",\s*(\d+(?:\.\d+)?)", good[-1][2])
    calc = [d for d in done if d[0] == "calculate"]
    if not calc:
        return [("calculate", {"expression": f"({'+'.join(nums)})/{len(nums)}"})]
    text = f"{path} 的平均分數是 {calc[-1][2]}"
    out = re.search(r"\w+\.txt", user, re.A)
    if out and "write_file" in tools:
        w = [d for d in done if d[0] == "write_file"]
        if not w:
            return [("write_file", {"path": out.group(), "content": text + "\n"})]
        if w[-1][2].startswith("錯誤"):
            return f"{text}，但沒有寫入檔案：{w[-1][2]}"
        return f"{text}，已寫入 {out.group()}。"
    return text + "。"


def play_delegate(user, done):
    if not done:
        return [("delegate", {"task": f"算出 {f} 的平均分數"})
                for f in re.findall(r"\w+\.csv", user, re.A)]
    text = "\n".join(d[2] for d in done if d[0] == "delegate")
    w = [d for d in done if d[0] == "write_file"]
    if not w:
        return [("write_file", {"path": "compare.txt", "content": text + "\n"})]
    if w[-1][2].startswith("錯誤"):
        return f"{text}\n但沒有寫入檔案：{w[-1][2]}"
    return "兩班的平均都算好了，已寫入 compare.txt。"
