# -*- coding: utf-8 -*-
"""验证「已部署的 server.exe 环境」能否真的走 HTTPS 调火山方舟。

做法：把 server 目录设为 sys.path（模拟免安装布局），只 import ssl +
urllib.request 发一个最小请求，确认 _ssl.pyd / libssl-1_1.dll 能被加载、
证书链能被验证。
"""
import os
import sys
import json
import time

SDIR = r'D:/小游戏/server'
sys.path.insert(0, SDIR)
os.environ['PATH'] = SDIR + os.sep + os.environ.get('PATH', '')

print('=' * 70)
try:
    import ssl
    print('ssl        OK', ssl.OPENSSL_VERSION)
except Exception as e:
    print('ssl        FAIL %r' % (e,))
    sys.exit(1)

try:
    ctx = ssl.create_default_context()
    n = len(ctx.get_ca_certs())
    print('默认 CA 证书数 = %d' % n)
except Exception as e:
    print('默认 CA  FAIL %r' % (e,))

import urllib.request
API = 'https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions'
# key 不硬编码：从 teacher 端 guard_ai.txt 读取（该文件已加入 .gitignore，不会上传）
KEY = ''
for _line in open(os.path.join(SDIR, 'guard_ai.txt'), encoding='utf-8-sig', errors='ignore'):
    if _line.strip().lower().startswith('key='):
        KEY = _line.strip().split('=', 1)[1].strip()
        break
MODEL = 'doubao-seed-2.0-mini'
body = {'model': MODEL,
        'messages': [{'role': 'user', 'content': '只回两个字：通了'}],
        'max_tokens': 40}
req = urllib.request.Request(
    API, data=json.dumps(body).encode('utf-8'),
    headers={'Content-Type': 'application/json',
             'Authorization': 'Bearer ' + KEY}, method='POST')
t0 = time.time()
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read().decode('utf-8')
    el = time.time() - t0
    j = json.loads(raw)
    print('HTTPS      OK  %.2fs  content=%r' %
          (el, j['choices'][0]['message'].get('content')))
except Exception as e:
    print('HTTPS      FAIL %r' % (e,))
    print('  -> 若为证书错误，需要给 server 目录放 cacert.pem 并在代码里指定')
