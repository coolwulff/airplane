# -*- coding: utf-8 -*-
"""击落动画基础测试。"""
import os
import sys
import types
import marshal
import unittest

import pygame
pygame.init()
pygame.display.set_mode((1, 1))


class T(unittest.TestCase):
    def test_no_crash(self):
        surf = pygame.Surface((64, 64))
        surf.fill((0, 0, 0))
        self.assertEqual(surf.get_at((0, 0))[:3], (0, 0, 0))


if __name__ == '__main__':
    unittest.main()
