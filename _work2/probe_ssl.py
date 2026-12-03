# -*- coding: utf-8 -*-
"""检查原版 exe 的 PYZ 里是否带 ssl / urllib / http 等 AI 出题模块。
关键：PyInstaller 的 PYZ 是 zlib 压缩的 archive，TOC 在 raw[toff:] 的 marshal 列表。
"""
import struct
import marshal
import zlib

MAGIC = b'MEI\014\013\012\013\016'
COOKIE = struct.Struct('!8sIIII64s')
ENTRY = struct.Struct('!IIIIBc')


def parse(exe_path):
    data = open(exe_path, 'rb').read()
    cpos = data.rfind(MAGIC)
    _m, pkg_len, toc_off, toc_len, _pv, _pl = \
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


def pyz_names(exe_path):
    data, astart, entries = parse(exe_path)
    pyz = [e for e in entries if e[0] == 'PYZ-00.pyz']
    if not pyz:
        return [], []
    _, pos, clen, cflag = pyz[0]
    raw = data[astart + pos: astart + pos + clen]
    if cflag:
        raw = zlib.decompress(raw)
    toff = struct.unpack('>I', raw[8:12])[0]
    toc = marshal.loads(raw[toff:])
    return [t[0] for t in toc], entries


for exe in (r'D:/小游戏/_backup_exe_20261123/server.exe.orig',
            r'D:/小游戏/_backup_exe_20261123/client.exe.orig'):
    print('=' * 72)
    print(exe.split('/')[-1])
    names, entries = pyz_names(exe)
    print('  PYZ 模块数 = %d ; CArchive 顶层条目 = %d' % (len(names), len(entries)))
    print('  顶层条目:', [e[0] for e in entries][:14])
    want = ['ssl', '_ssl', 'hashlib', '_hashlib', 'urllib.request',
            'urllib', 'http.client', 'socket', 'threading', 'queue',
            'json', 'email', 'base64', 'hmac', 'secrets', 'random',
            'collections', 'time', 'os', 'struct', 'binascii',
            'select', 'signal', 'uuid', 'operator', 'asyncore', 'encodings']
    miss = []
    for w in want:
        got = w in names
        if not got:
            miss.append(w)
        print('  %-16s %s' % (w, 'YES' if got else '---'))
    print('  缺失:', miss)
