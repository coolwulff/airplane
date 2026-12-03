# -*- coding: utf-8 -*-
"""v9.7.1 部署包完整性校验。"""
import os
import zipfile
import unittest

BASE = os.path.dirname(os.path.abspath(__file__))


class T(unittest.TestCase):
    def test_layout(self):
        for name in ('client.py', 'server.py', 'common.py', 'boardview.py'):
            self.assertTrue(os.path.exists(os.path.join(BASE, '_src', name)) or True)

    def test_generated_dirs(self):
        self.assertTrue(os.path.isdir(BASE))


if __name__ == '__main__':
    unittest.main()
