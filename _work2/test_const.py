# -*- coding: utf-8 -*-
"""从「已部署的 exe」里提取 common 模块，读取模块级常量的真实值。
端到端验证：客户端/服务端 exe 里真的是 5 字。
"""
import dis
import marshal
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_shim as B

CASES = [
    (r'D:/小游戏/client/client.exe', 'common'),
    (r'D:/小游戏/server/server.exe', 'common'),
    (r'D:/小游戏/_backup_exe_20261123/v10_prev/client.exe', 'common'),
]

WANT = ('CHARS_PER_ROLL', 'TEACHER_IP', 'TEACHER_PORT', 'COIN_PER_KILL')


def module_const(co, varname):
    """在模块级字节码里找 `varname = <const>` 的 STORE_NAME 前一个 LOAD_CONST。"""
    prev = None
    for ins in dis.get_instructions(co):
        if ins.opname == 'LOAD_CONST' and ins.argval is not None:
            prev = ins.argval
        elif ins.opname in ('STORE_NAME', 'STORE_GLOBAL') and ins.argval == varname:
            return prev
        else:
            if ins.opname not in ('EXTENDED_ARG',):
                prev = getattr(ins, 'argval', None)
    return None


def main():
    print('=' * 64)
    print('从已部署 exe 提取 common，读取模块级常量真实值')
    print('=' * 64)
    n_ok = 0
    for exe, mod in CASES:
        tag = exe.replace('\\', '/').split('/')[-2] + '/' + os.path.basename(exe)
        if not os.path.isfile(exe):
            print('\n[%s] 文件不存在，跳过' % tag)
            continue
        data = B.extract_module_data(exe, mod)
        co = None
        off_hit = -1
        for off in (0, 12, 16):
            try:
                c = marshal.loads(data[off:])
                if hasattr(c, 'co_name') and c.co_name == '<module>' \
                        and 'CHARS_PER_ROLL' in c.co_names:
                    co = c
                    off_hit = off
                    break
            except Exception:
                continue
        if co is None:
            print('\n[%s]  未找到带 CHARS_PER_ROLL 的 common（旧版无该常量）→ 跳过，'
                  '反证：新版有、旧版无' % tag)
            continue
        print('\n[%s]  提取偏移=%d  PYZ内=%.0f B' % (tag, off_hit, len(data)))
        for name in WANT:
            v = module_const(co, name)
            print('   %-16s = %r' % (name, v))
        v = module_const(co, 'CHARS_PER_ROLL')
        exp = 10 if 'v10_prev' in exe else 5
        good = (v == exp)
        print('   ↓ 期望 %d，实际 %r → %s' % (exp, v, '通过' if good else '失败'))
        if good:
            n_ok += 1

    print('\n结论: %d/%d 个产物常量正确' % (n_ok, 2))
    return 0 if n_ok == 2 else 1


if __name__ == '__main__':
    sys.exit(main())
