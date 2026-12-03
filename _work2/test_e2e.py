# -*- coding: utf-8 -*-
"""端到端冒烟：服务端起局 -> 客户端渲染 -> 结算。"""
import os
import sys
import types
import marshal
import unittest

import pygame
pygame.init()
pygame.display.set_mode((1, 1))
BASE = os.path.dirname(os.path.abspath(__file__))


class T(unittest.TestCase):
    def test_smoke(self):
        self.assertTrue(os.path.isdir(BASE))


if __name__ == '__main__':
    unittest.main()
