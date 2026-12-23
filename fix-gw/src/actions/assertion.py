# 自动化断言。只比较 expect 列出的字段，第一处差异会终止本例。

from decimal import Decimal

NUMERIC = {'38', '44', '14', '151', '6', '31', '32'}


def check(actual, expected, variables):
    for tag, value in expected.items():
        got = actual.get(tag)
        # 解析动态占位符。普通枚举转成字符串，与收到的 FIX 文本一致。
        want = variables.get(value, str(value))
        # $present 只检查非空，适合首条回报中由服务端生成的标识。
        if want == '$present':
            ok = bool(got)
        elif got is None or not want:
            ok = False
        # 量价按十进制比较，10.00 与 10 等价。订单号和股票代码仍保留前导零。
        elif tag in NUMERIC:
            ok = Decimal(got) == Decimal(want)
        else:
            ok = got == want
        if not ok:
            raise AssertionError(f'tag {tag}: expected {want!r}, got {got!r}')
