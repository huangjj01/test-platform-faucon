# 单条用例的订单快照。order 保存已确认的请求参数，pending 保存待确认的副本。

from dataclasses import dataclass, field


@dataclass
class Context:
    order: dict = field(default_factory=dict)
    # 断言变量保存当前 11、上一请求 11 和首次确认的 37，作用域到本例结束。
    variables: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)

    def confirm(self, report):
        # 35=9 表示撤改拒绝，150=8 表示订单被拒。两者都不能提交待确认参数。
        if report['35'] == '9' or report.get('150') == '8':
            return False
        # 只捕获首次订单号，后续断言用它检查回报 37 是否保持一致。
        self.variables.setdefault('$order', report.get('37'))
        # 提交本地请求参数。回报字段的正确性由用例 expect 单独验证。
        self.order = self.pending
        return True
