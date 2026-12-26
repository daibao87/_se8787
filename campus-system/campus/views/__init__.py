from flask import flash

from ..rules import RuleError


def attempt(action, *args, success=None, **kwargs):
    """執行動作並把結果顯示給使用者。成功回傳 True。"""
    try:
        result = action(*args, **kwargs)
    except RuleError as error:
        flash(str(error), "error")
        return False
    if success:
        flash(success(result) if callable(success) else success, "ok")
    return True
