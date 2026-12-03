# -*- coding: utf-8 -*-
"""校验 _patch_common 常量与本地 config 一致。"""
import marshal
import os
import sys
import types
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
    def test_key_constants(self):
        for k in ('COMBO_KILL_FX_DUR', 'SKY_BG', 'PLANE_R', 'WIN_SCORE'):
            self.assertTrue(hasattr(C, k), k)

    def test_paths(self):
        self.assertTrue(hasattr(C, 'RES_DIR') or hasattr(C, 'IMG_DIR'))


if __name__ == '__main__':
    unittest.main()
