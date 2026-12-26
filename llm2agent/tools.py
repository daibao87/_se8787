"""tools.py：工具 = 一個普通的 Python 函式 + 一份給模型看的說明書（schema）。"""
import ast
import operator
from pathlib import Path

WORK = (Path(__file__).parent / "work").resolve()   # Agent 只准碰這個資料夾


def _path(name):
    p = (WORK / name).resolve()
    if not p.is_relative_to(WORK):
        raise PermissionError(f"不能存取工作資料夾以外的路徑：{name}")
    return p


def list_files():
    return "\n".join(sorted(p.name for p in WORK.iterdir() if p.is_file())) or "（沒有檔案）"


def read_file(path):
    return _path(path).read_text(encoding="utf-8")


def write_file(path, content):
    _path(path).write_text(content, encoding="utf-8")
    return f"已寫入 {path}（{len(content)} 字）"


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.USub: operator.neg}


def calculate(expression):
    """只允許四則運算。直接用 eval() 等於讓模型在你的電腦上執行任意程式。"""
    def ev(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("只支援數字與 + - * / ( )")
    return str(ev(ast.parse(expression, mode="eval").body))


def schema(name, description, **params):
    """產生說明書。為了好讀，本教材的參數一律是必填字串。"""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object",
                       "properties": {k: {"type": "string", "description": v}
                                      for k, v in params.items()},
                       "required": list(params)}}}


# 名稱 -> (函式, 說明書)
TOOLS = {
    "list_files": (list_files, schema("list_files", "列出工作資料夾裡的所有檔案")),
    "read_file": (read_file, schema("read_file", "讀取一個文字檔", path="檔名，例如 a.csv")),
    "write_file": (write_file, schema("write_file", "寫入文字檔，會覆蓋舊內容",
                                      path="檔名", content="完整內容")),
    "calculate": (calculate, schema("calculate", "計算四則運算，需要算數時一律用它",
                                    expression="例如 (90+80)/2")),
}
