# -*- coding: utf-8 -*-
"""把 v9.4.0 补丁（网络修复 + 撞机代币 + 道具 + 起飞显示）打进 exe。

从【原始 exe】出发（_backup_exe_20261123/*.orig），打入两个模块：
  - common   : v9.4.0 shim（原 40 函数原字节码整体嵌入 + 增量补丁）
  - boardview: 反编译版重编译（已修复 zero-width 文本崩溃）

必须在 Python 3.7 下运行（marshal 字节码格式须与目标 exe 一致）。
"""
import os
import sys
import struct
import marshal
import zlib

MAGIC = b'MEI\014\013\012\013\016'
COOKIE = struct.Struct('!8sIIII64s')
ENTRY = struct.Struct('!IIIIBc')

SRC_CLIENT = r'D:/小游戏/_backup_exe_20261123/client.exe.orig'
SRC_SERVER = r'D:/小游戏/_backup_exe_20261123/server.exe.orig'
OUT_DIR = r'D:/小游戏/_work2/out'
COMMON_SHIM = r'D:/小游戏/_work2/common_new.marshalled'
BOARDVIEW_SRC = r'D:/小游戏/_src/boardview_fixed.py'


def build_codes():
    # common：shim（由 build_shim.py 生成并在 test_v2.py 中验证过）
    raw = open(COMMON_SHIM, 'rb').read()
    co = marshal.loads(raw)
    assert co.co_name == '<module>', co.co_name
    assert '_patch_server_broadcast' in co.co_names
    assert '_patch_server_rules' in co.co_names
    codes = {'common': raw}

    # boardview：编译修复版（31 函数零差异已在早前验证）
    if os.path.isfile(BOARDVIEW_SRC):
        with open(BOARDVIEW_SRC, 'r', encoding='utf-8') as f:
            src = f.read()
        co2 = compile(src, 'boardview.py', 'exec')
        codes['boardview'] = marshal.dumps(co2)
    return codes


def parse_carchive(data):
    cpos = data.rfind(MAGIC)
    assert cpos > 0, 'cookie not found'
    magic, pkg_len, toc_off, toc_len, pyvers, pylib = COOKIE.unpack(data[cpos:cpos + 88])
    astart = len(data) - pkg_len
    toc_data = data[astart + toc_off: astart + toc_off + toc_len]
    entries, p = [], 0
    while p < len(toc_data):
        elen, pos, clen, ulen, cflag, tcode = ENTRY.unpack(toc_data[p:p + 18])
        assert elen >= 18
        name = toc_data[p + 18:p + elen].rstrip(b'\0').decode('utf-8')
        entries.append([elen, pos, clen, ulen, cflag, tcode, name])
        p += elen
    assert p == len(toc_data)
    return dict(cpos=cpos, astart=astart, pkg_len=pkg_len, toc_off=toc_off,
                toc_len=toc_len, pyvers=pyvers, pylib=pylib, entries=entries,
                toc_data=toc_data)


def patch_pyz(pyz_data, codes):
    assert pyz_data[:4] == b'PYZ\0', pyz_data[:4]
    toc_off = struct.unpack('>I', pyz_data[8:12])[0]
    toc = marshal.loads(pyz_data[toc_off:])
    assert isinstance(toc, list)
    names = [t[0] for t in toc]
    for name in codes:
        assert name in names, '%s not in PYZ' % name

    pos = toc_off
    newpos = {}
    parts = []
    for n, v in toc:
        if n in codes:
            pl = zlib.compress(codes[n], 9)
            newpos[n] = (v[0], pos, len(pl))
            parts.append(pl)
            pos += len(pl)
    blob = b''.join(parts)
    new_toc_off = pos
    ntoc = [(n, newpos.get(n, v)) for n, v in toc]
    out = (pyz_data[:8] + struct.pack('>I', new_toc_off)
           + pyz_data[12:toc_off] + blob + marshal.dumps(ntoc))

    # 自检：替换模块解压正确，其余模块逐字节不变
    otoc = {n: v for n, v in toc}
    for n, (t, p_, ln) in ntoc:
        if n in codes:
            assert zlib.decompress(out[p_:p_ + ln]) == codes[n], n
        else:
            opos, oln = otoc[n][1], otoc[n][2]
            assert out[p_:p_ + ln] == pyz_data[opos:opos + oln], n
    return out


def patch_exe(src_exe, dst_exe, codes):
    data = open(src_exe, 'rb').read()
    ca = parse_carchive(data)
    pyz_ent = [e for e in ca['entries'] if e[6] == 'PYZ-00.pyz']
    assert len(pyz_ent) == 1
    pe = pyz_ent[0]
    pyz_data = data[ca['astart'] + pe[1]: ca['astart'] + pe[1] + pe[2]]
    if pe[4]:
        pyz_data = zlib.decompress(pyz_data)
    new_pyz = patch_pyz(pyz_data, codes)
    print('  PYZ: %d -> %d bytes' % (len(pyz_data), len(new_pyz)))

    payload = zlib.compress(new_pyz) if pe[4] else new_pyz
    pe[1] = ca['toc_off']
    pe[2] = len(payload)
    pe[3] = len(new_pyz)
    new_toc_data = b''.join(
        ENTRY.pack(e[0], e[1], e[2], e[3], e[4], e[5])
        + e[6].encode('utf-8').ljust(e[0] - 18, b'\0')
        for e in ca['entries'])
    assert len(new_toc_data) == len(ca['toc_data'])

    new_toc_off = ca['toc_off'] + len(payload)
    new_pkg_len = new_toc_off + len(new_toc_data) + 88
    new_cookie = COOKIE.pack(MAGIC, new_pkg_len, new_toc_off,
                             len(new_toc_data), ca['pyvers'], ca['pylib'])
    out = (data[:ca['astart']]
           + data[ca['astart']:ca['astart'] + ca['toc_off']]
           + payload + new_toc_data + new_cookie)

    # 自检 1：重新解析
    ca2 = parse_carchive(out)
    assert len(ca2['entries']) == len(ca['entries'])
    # 自检 2：除 PYZ 外所有条目逐字节不变
    for a, b in zip(ca['entries'], ca2['entries']):
        assert a[6] == b[6]
        if a[6] == 'PYZ-00.pyz':
            continue
        assert (a[1], a[2], a[3], a[4], a[5]) == (b[1], b[2], b[3], b[4], b[5]), a[6]
        assert (data[ca['astart'] + a[1]:ca['astart'] + a[1] + a[2]]
                == out[ca2['astart'] + b[1]:ca2['astart'] + b[1] + b[2]]), a[6]
    # 自检 3：PE stub 一致
    assert out[:ca['astart'] + ca['toc_off']] == data[:ca['astart'] + ca['toc_off']]

    os.makedirs(os.path.dirname(dst_exe), exist_ok=True)
    with open(dst_exe, 'wb') as f:
        f.write(out)
    print('  OK: %s (%d bytes)' % (dst_exe, len(out)))


def main():
    codes = build_codes()
    print('patched modules: ' + ', '.join(
        '%s(%d B)' % (k, len(v)) for k, v in codes.items()))
    for src, dst in [
        (SRC_CLIENT, OUT_DIR + '/client_new.exe'),
        (SRC_SERVER, OUT_DIR + '/server_new.exe'),
    ]:
        print('patching', src)
        patch_exe(src, dst, codes)


if __name__ == '__main__':
    main()
