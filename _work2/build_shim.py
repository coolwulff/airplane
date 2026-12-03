# -*- coding: utf-8 -*-
"""把 common_patched_v2.py 编译成 pyc，并把占位符常量替换为原版 module code。

必须用 Python 3.7 运行（目标 exe 的字节码版本）。
原版 common.pyc 直接从 client.exe.orig 的 PYZ-00.pyz 里提取，
不依赖任何解包目录，因此整个打包链路是自包含的。

产物：common_new.marshalled（可直接 zlib 压进 PYZ-00.pyz）
"""
import marshal
import struct
import sys
import types
import zlib

SHIM_SRC = r'D:/小游戏/_src/common_patched_v2.py'
ORIG_EXE = r'D:/小游戏/_backup_exe_20261123/client.exe.orig'
OUT = r'D:/小游戏/_work2/common_new.marshalled'
PLACEHOLDER = 305419896

MAGIC = b'MEI\014\013\012\013\016'
COOKIE = struct.Struct('!8sIIII64s')
ENTRY = struct.Struct('!IIIIBc')

assert sys.version_info[:2] == (3, 7), \
    'must run on Python 3.7, got %s' % (sys.version,)


def _parse_carchive(exe_path):
    data = open(exe_path, 'rb').read()
    cpos = data.rfind(MAGIC)
    assert cpos > 0, 'CArchive cookie not found'
    _magic, pkg_len, toc_off, toc_len, _pv, _plib = \
        COOKIE.unpack(data[cpos:cpos + 88])
    astart = len(data) - pkg_len
    toc = data[astart + toc_off: astart + toc_off + toc_len]

    entries, p = [], 0
    while p < len(toc):
        elen, pos, clen, ulen, cflag, tcode = ENTRY.unpack(toc[p:p + 18])
        name = toc[p + 18:p + elen].rstrip(b'\0').decode('utf-8')
        entries.append((name, pos, clen, cflag))
        p += elen
    return data, astart, entries


def extract_module_data(exe_path, modname='common'):
    """取出指定模块的 marshal 字节。

    两种位置都支持：
      - 顶层脚本（如 server，PyInstaller 的 __main__，直接放在 CArchive）
      - 包内模块（如 common，压在 PYZ-00.pyz 里）
    """
    data, astart, entries = _parse_carchive(exe_path)

    top = [e for e in entries if e[0] == modname]
    if top:
        _, pos, clen, cflag = top[0]
        raw = data[astart + pos: astart + pos + clen]
        return zlib.decompress(raw) if cflag else raw

    pyz = [e for e in entries if e[0] == 'PYZ-00.pyz']
    assert len(pyz) == 1, 'PYZ entry not found'
    _, pos, clen, cflag = pyz[0]
    raw = data[astart + pos: astart + pos + clen]
    if cflag:
        raw = zlib.decompress(raw)

    toff = struct.unpack('>I', raw[8:12])[0]
    pytoc = marshal.loads(raw[toff:])
    hit = [t for t in pytoc if t[0] == modname]
    assert hit, '%s not in PYZ' % modname
    _t, mpos, mlen = hit[0][1]
    return zlib.decompress(raw[mpos:mpos + mlen])


def load_orig_code():
    """原版 common 的 module code。"""
    return load_orig_code2(ORIG_EXE, 'common')


def load_orig_code2(exe_path, modname='common'):
    """从 exe 提取指定模块的 module code。

    顶层脚本条目（server）带 12/16 字节 pyc 头；PYZ 内的 common 是纯
    marshal 数据。两种偏移都试一遍，按 co_name == '<module>' 认。
    """
    blob = extract_module_data(exe_path, modname)
    for off in (0, 12, 16):
        try:
            co = marshal.loads(blob[off:])
        except Exception:
            continue
        if getattr(co, 'co_name', None) == '<module>':
            return co
    raise RuntimeError('cannot load %s code object from %s'
                       % (modname, exe_path))


def replace_py37(co, old, new):
    """3.7 无 co.replace，手工重建 CodeType。"""
    consts = []
    for c in co.co_consts:
        if isinstance(c, types.CodeType):
            consts.append(replace_py37(c, old, new))
        elif isinstance(c, int) and not isinstance(c, bool) and c == PLACEHOLDER:
            consts.append(new)
        else:
            consts.append(c)
    return types.CodeType(
        co.co_argcount, co.co_kwonlyargcount, co.co_nlocals, co.co_stacksize,
        co.co_flags, co.co_code, tuple(consts), co.co_names, co.co_varnames,
        co.co_filename, co.co_name, co.co_firstlineno, co.co_lnotab,
        co.co_freevars, co.co_cellvars)


def main():
    src = open(SHIM_SRC, encoding='utf-8').read()
    co = compile(src, 'common.py', 'exec')

    orig = load_orig_code()
    assert orig.co_name == '<module>', orig.co_name
    n_orig = len([c for c in orig.co_consts if isinstance(c, types.CodeType)])

    assert PLACEHOLDER in [c for c in co.co_consts if isinstance(c, int)], \
        'placeholder not found in shim'

    new = replace_py37(co, PLACEHOLDER, orig)

    # 自检 1：占位符已消失，原版 code 已嵌入
    assert PLACEHOLDER not in [c for c in new.co_consts if isinstance(c, int)]
    assert orig in new.co_consts

    raw = marshal.dumps(new)
    open(OUT, 'wb').write(raw)

    # 自检 2：产物可加载，关键符号齐全
    back = marshal.loads(raw)
    need = ('_patch_server_broadcast', '_patch_server_rules',
            '_patch_client_ui', '_draw_fx', '_scan_targets',
            '_draw_combo', '_install_combo_hook', '_combo_trigger',
            '_auto_shop', 'COMBO_NEED', 'AUTO_BUY_ORDER', 'COMBO_KILL_CHANCE',
            '_read_combo_cfg', '_combo_cfg_path', '_ensure_combo_cfg_file',
            '_parse_chance', '_parse_bool', 'COMBO_CFG_FILE',
            # v9.7 前方击落 + 天梯榜（模块级函数/常量）
            '_draw_down_fx', '_draw_kill_ladder', '_fx_label_dark',
            '_draw_teacher_ladder', '_fc_teacher_ui_hook',
            '_draw_teacher_teams', '_wrap_text', 'team_need', 'team_need_label',
            '_draw_item_banner', 'FX_PRIO',
            'FX_DUR', 'FX_COLOR', 'FX_TEXT',
            # v9.7.2 守护机制 AI 配置（key 走 guard_ai.txt，不编译进 exe）
            '_gd_ai_cfg', '_gd_ai_cfg_path', '_ensure_gd_ai_cfg_file',
            'GD_AI_CFG_FILE', '_gd_ai_diag')
    # 只在嵌套函数 / 类属性里用的名字不会出现在模块 co_names 里，单独放行。
    # v9.7 的 _fc_is_airborne / _fc_is_ahead / _fc_kill_credit 等全部定义在
    # _patch_server_rules 内部（闭包）并挂到 SC 上，模块作用域本就没有它们。
    soft = ('_fc_bind_app', '_fc_kill_count', '_fc_is_airborne', '_fc_is_ahead',
            '_fc_ring_index', '_fc_kill_credit', '_fc_kill_ladder',
            '_fc_reset_kills')
    miss = [n for n in need if n not in back.co_names]
    assert not miss, 'missing names: %s' % miss

    print('OK  shim=%d B  orig_nested=%d  shim_nested=%d' % (
        len(raw), n_orig,
        len([c for c in new.co_consts if isinstance(c, types.CodeType)])))
    print('symbols:', [n for n in need if n in back.co_names])


if __name__ == '__main__':
    main()
