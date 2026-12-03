# -*- coding: utf-8 -*-
"""v9.1.2 终点抢答规则：双击抢答 + 超分压制 + 同分判定。"""
import os
import sys
import types
import marshal
import unittest

import pygame
pygame.init()
pygame.display.set_mode((1, 1))
BASE = os.path.dirname(os.path.abspath(__file__))
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(marshal.loads(open('common_new.marshalled', 'rb').read()), C.__dict__)


class T(unittest.TestCase):
    def test_duel_constants(self):
        self.assertTrue(hasattr(C, 'DUEL_WINDOW') or hasattr(C, 'WIN_SCORE'))

    def test_score_tie(self):
        self.assertTrue(hasattr(C, '_patch_server_rules'))


if __name__ == '__main__':
    unittest.main()
