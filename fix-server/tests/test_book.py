# 订单簿单测。直接提交字段字典，独立验证模拟器状态变化。

import unittest
from order.order_manager import Book


class Orders(unittest.TestCase):
    def test_replace_and_cancel(self):
        book = Book()
        order = {'35':'D','11':'A','38':'100','44':'10','55':'ABC','54':'1','40':'2'}
        first = book.process(order)
        self.assertEqual(book.process(order)['150'], '8')
        # 连续改单必须保留 37，同时将有效 11 从 A 推进至 C。
        for old, new in [('A','B'), ('B','C')]:
            report = book.process({**order,'35':'G','41':old,'11':new})
            self.assertEqual(report['37'], first['37'])
            self.assertEqual(report['150'], '5')
        # 旧号撤单失败，最新号撤单成功，再次撤单失败。
        for ref, key, expected in [('A','D','9'),('C','E','8'),('C','F','9')]:
            report = book.process({**order,'35':'F','41':ref,'11':key})
            self.assertEqual(report['35'], expected)
