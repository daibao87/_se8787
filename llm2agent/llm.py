"""llm.py：整套教材唯一會「碰到模型」的地方。只用標準函式庫，沒有任何框架。

用環境變數 LLM 選擇模型：
  fake    （預設）假模型，照劇本回答。不用金鑰、不用網路，先看懂流程用
  ollama  本機模型，要先執行 ollama pull qwen3:8b
  gemini  要先設定環境變數 GEMINI_API_KEY
其他相容 OpenAI 格式的服務：設定 LLM_BASE_URL、LLM_MODEL、LLM_API_KEY
設定 LLM_DEBUG=1 會印出每次送出與收到的原始 JSON。
"""
import json
import os
import urllib.error
import urllib.request

PRESETS = {
    "fake":   ("", "fake", ""),
    "ollama": ("http://localhost:11434/v1", "qwen3:8b", "ollama"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai",
               "gemini-3.8-flash", os.getenv("GEMINI_API_KEY", "")),
}
PROVIDER = os.getenv("LLM", "custom" if os.getenv("LLM_BASE_URL") else "fake")
_url, _model, _key = PRESETS.get(PROVIDER, ("", "", ""))
BASE_URL = os.getenv("LLM_BASE_URL", _url).rstrip("/")
MODEL = os.getenv("LLM_MODEL", _model)
API_KEY = os.getenv("LLM_API_KEY", _key)
DEBUG = os.getenv("LLM_DEBUG") == "1"


def show(title, data):
    print(f"--- {title} ---\n{json.dumps(data, ensure_ascii=False, indent=2)}")


def chat(messages, tools=None):
    """送出整串 messages，拿回模型的一則 message（dict）。這就是 LLM API 的全部。"""
    body = {"model": MODEL, "messages": messages}
    if tools:
        body["tools"] = tools
    if DEBUG:
        show("送出", body)

    if PROVIDER == "fake":
        import fake_llm
        data = fake_llm.respond(body)
    else:
        data = _post(body)

    if DEBUG:
        show("收到", data)
    return data["choices"][0]["message"]


def _post(body):
    if not BASE_URL:
        raise SystemExit(f"不認得 LLM={PROVIDER}，可用：{', '.join(PRESETS)}")
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {API_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API 回傳錯誤 {e.code}：{e.read().decode('utf-8', 'replace')}")
    except urllib.error.URLError as e:
        raise SystemExit(f"連不上 {BASE_URL}：{e.reason}")
