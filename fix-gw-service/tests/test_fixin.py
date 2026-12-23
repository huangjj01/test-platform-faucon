import unittest
from fixin import normalize,Quota,check_config

order={'35':'D','11':'X','55':'600000','54':'1','38':'100','40':'2','44':'10',
       '1':'A','15':'CNY','207':'SSE','9102':'C','9107':'1','9111':'B'}


class Protocol(unittest.TestCase):
    def test_config(self):
        with self.assertRaisesRegex(ValueError,'FIX_CLIENT_ID'):
            check_config({'FIX_VERSION':'FIX.4.4'})

    def test_fields(self):
        self.assertEqual(normalize(order)['21'],'1')
        for edit in [{'35':'G'},{'9102':''},{'9111':'A','54':'2'},{'40':'1','9111':'A'},
                     {'44':''},{'6061':'10','6062':'20260101-00:00:01','6063':'20260101-00:00:02'}]:
            with self.assertRaises(ValueError):
                normalize({**order,**edit})

    def test_cancel(self):
        normalize({'35':'F','11':'Y','41':'X','1':'A','60':'20260101-00:00:00.000'})

    def test_quota(self):
        q=Quota()
        q.update(None)
        with self.assertRaises(ValueError):
            q.take('D')
        q.update('{"enabled":true,"windowSeconds":1,"maxMessagesPerWindow":2,"perTypeQuota":{"D":1}}')
        q.take('D')
        with self.assertRaises(ValueError):
            q.take('D')
        q.take('F')
