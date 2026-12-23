# 客户端单测。以内存文件和手工入队的回报代替外部 FIX 连接。

import unittest
from engine.case_parser import load
from actions.assertion import check
from gateway.application import Gateway
from unittest.mock import patch


class Cases(unittest.TestCase):
    # 先打乱步骤顺序，再制造重复序号，覆盖排序与拒绝两条路径。
    def test_sort(self):
        import json
        data = [{'name':'demo','data':[{'sequence':2,'action':'assert','expect':{'39':0}},
                {'sequence':1,'action':'place','qty':1,'price':10,'symbol':'ABC','side':1}]}]
        with patch('builtins.open', unittest.mock.mock_open(read_data=json.dumps(data))):
            self.assertEqual(load('test')[0]['data'][0]['action'], 'place')
        data[0]['data'][0]['sequence'] = 1
        with patch('builtins.open', unittest.mock.mock_open(read_data=json.dumps(data))):
            with self.assertRaises(ValueError):
                load('test')

    # 验证无关消息被跳过，已消费的回报不会被下一次等待重复使用。
    def test_early_and_late(self):
        gw = Gateway()
        gw.inbox.put({'11':'old','35':'8'})
        gw.inbox.put({'11':'new','35':'8'})
        self.assertEqual(gw.receive('new', 1)['11'], 'new')
        with self.assertRaises(TimeoutError):
            gw.receive('new', 0.01)

    # 检查量价精度、错误预期及缺失字段。
    def test_tags(self):
        check({'44':'10.00'}, {'44':10}, {})
        for expected in ({'44':11}, {'37':'$present'}):
            with self.assertRaises(AssertionError):
                check({'44':'10.00'}, expected, {})
