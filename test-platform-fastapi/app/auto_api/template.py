"""把 ``${name}`` 替换成前面步骤提取出的变量。

字符串整体就是一个 ``${name}`` 时，替换结果保持原类型（数字、dict 不会被转成字符串），
这样提取出的对象可以原样放进下一步的 body。
混在其它文本里的占位符一律转成字符串；值为 None 时替换成空串。
任一变量未定义都抛 RenderError，并带上全部缺失的名字。
"""

import re

_VAR = re.compile(r'\$\{(\w+)\}')
_ONLY_VAR = re.compile(r'^\$\{(\w+)\}$')


class RenderError(ValueError):
    def __init__(self, names):
        self.names = list(dict.fromkeys(names))
        super().__init__('未定义变量 ' + ', '.join(self.names))


def render_value(value, variables):
    """递归渲染 str / dict / list。其它类型原样返回。"""
    variables = variables or {}
    if isinstance(value, str):
        return _render_string(value, variables)
    if isinstance(value, dict):
        return {key: render_value(item, variables) for key, item in value.items()}
    if isinstance(value, list):
        return [render_value(item, variables) for item in value]
    return value


def _render_string(value, variables):
    only = _ONLY_VAR.match(value.strip())
    if only:
        name = only.group(1)
        if name not in variables:
            raise RenderError([name])
        return variables[name]
    missing = [name for name in _VAR.findall(value) if name not in variables]
    if missing:
        raise RenderError(missing)
    def repl(match):
        resolved = variables[match.group(1)]
        if resolved is None:
            return ''
        return str(resolved)
    return _VAR.sub(repl, value)
