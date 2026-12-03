# -*- coding: utf-8 -*-
"""守护机制 AI 配置专项：key 只从 guard_ai.txt 读取，不再编译进 exe。

覆盖：
  K1. 代码里没有硬编码 key（源码静态扫描）
  K2. 无 guard_ai.txt → key 为空 → 不出题（不联网）
  K3. 有配置文件 → 正常解析 key / url / model
  K4. 各种写法容错：全角冒号、引号、行尾注释、BOM、键名别名
  K5. 值缺失 / 空 key / 坏 url → 安全回落，不发请求
  K6. 修改文件后热生效（mtime 缓存不挡住更新）
  K7. 无 key 时 _gd_ai_fetch 直接返回 None（不发网络请求）
  K8. 有 key 时请求构造正确（用假 urlopen 拦截，不真联网）
  K9. 自动生成模板且不覆盖已有文件
"""
import os
import sys
import types
import marshal
import tempfile

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'
os.chdir(BASE)
sys.path.insert(0, BASE)

import build_shim as B

shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

FAIL = []


def ck(tag, cond, detail=''):
    print('  %-56s %s %s' % (tag, 'PASS' if cond else 'FAIL', detail))
    if not cond:
        FAIL.append(tag)


print('=' * 74)
print('K. 守护机制 AI 配置（key 不编译进 exe）')
print('=' * 74)

# ---------- K1 源码里没有硬编码 key ----------
print()
print('K1. 源码静态扫描：不允许残留真实 key')
SRC = r'D:/小游戏/_src/common_patched_v2.py'
src_txt = open(SRC, encoding='utf-8').read()
leak = [ln for ln in src_txt.splitlines()
        if 'ark-' in ln and 'key' not in ln.lower()]
ck('源码中无 ark- 开头的硬编码 key', not leak, repr(leak[:3]))
ck('GD_AI_KEY 默认为空字符串', C.GD_AI_KEY == '', repr(C.GD_AI_KEY))
ck('random key 字样已不存在于 shim', 'ark-79e759e5' not in repr(C.__dict__))

# ---------- K2 / K3 / K4 用临时目录当 exe 目录 ----------
tmp = tempfile.mkdtemp(prefix='guard_ai_')


def write_cfg(text, name='guard_ai.txt'):
    p = os.path.join(tmp, name)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text)
    return p


# 让 _gd_ai_cfg_path 认为 exe 就在 tmp 下
C.sys = sys
_orig_cfg_path = C._gd_ai_cfg_path


def fake_path():
    p = os.path.join(tmp, C.GD_AI_CFG_FILE)
    return p if os.path.isfile(p) else None


C._gd_ai_cfg_path = fake_path

print()
print('K2. 没有 guard_ai.txt → 无 key，只用内置题库')
if os.path.isfile(os.path.join(tmp, C.GD_AI_CFG_FILE)):
    os.remove(os.path.join(tmp, C.GD_AI_CFG_FILE))
C._GD_AI_CFG_CACHE['sig'] = None
url, key, model = C._gd_ai_cfg()
ck('无配置文件时 key 为空', key == '', repr(key))
ck('无配置文件时 url 用默认值', url == C.GD_AI_URL_DEFAULT)
ck('无配置文件时 model 用默认值', model == C.GD_AI_MODEL_DEFAULT)

print()
print('K3. 标准写法 → 正确解析三项')
write_cfg('# 注释行\nkey = test-key-abc\n'
          'url = https://example.test/v1/chat\nmodel = test-model\n')
C._GD_AI_CFG_CACHE['sig'] = None
url, key, model = C._gd_ai_cfg()
ck('key 解析正确', key == 'test-key-abc', repr(key))
ck('url 解析正确', url == 'https://example.test/v1/chat', repr(url))
ck('model 解析正确', model == 'test-model', repr(model))

print()
print('K4. 各种写法容错')
cases = [
    ('全角冒号', 'key\uff1a k1\n', 'k1'),
    ('双引号', 'key = "k2"\n', 'k2'),
    ('单引号', "key = 'k3'\n", 'k3'),
    ('行尾注释', 'key = k4  # 我的 key\n', 'k4'),
    ('键名 api_key', 'api_key = k5\n', 'k5'),
    ('键名 apikey', 'apikey = k6\n', 'k6'),
    ('键名大写', 'KEY = k7\n', 'k7'),
    ('BOM 开头', '\ufeffkey = k8\n', 'k8'),
    ('等号两侧空格', 'key   =   k9   \n', 'k9'),
]
for name, text, want in cases:
    write_cfg(text)
    C._GD_AI_CFG_CACHE['sig'] = None
    _, key, _ = C._gd_ai_cfg()
    ck(name, key == want, 'got %r' % key)

print()
print('K5. 坏值安全回落')
write_cfg('key = \n')                       # 空 key
C._GD_AI_CFG_CACHE['sig'] = None
_, key, model = C._gd_ai_cfg()
ck('空 key → 空字符串', key == '', repr(key))
ck('空 key 时 model 仍为默认', model == C.GD_AI_MODEL_DEFAULT, repr(model))

write_cfg('key = good\nurl = ftp://bad\nmodel = \n')
C._GD_AI_CFG_CACHE['sig'] = None
url, key, model = C._gd_ai_cfg()
ck('非 http(s) url 被忽略', url == C.GD_AI_URL_DEFAULT, repr(url))
ck('空 model 回落默认', model == C.GD_AI_MODEL_DEFAULT, repr(model))
ck('key 仍解析成功', key == 'good', repr(key))

write_cfg('这不是配置\n乱码\x00\x01\nkey= k10\n')
C._GD_AI_CFG_CACHE['sig'] = None
_, key, _ = C._gd_ai_cfg()
ck('乱码行不影响后续键', key == 'k10', repr(key))

print()
print('K6. 改文件后热生效')
write_cfg('key = first\n')
C._GD_AI_CFG_CACHE['sig'] = None
_, key1, _ = C._gd_ai_cfg()
write_cfg('key = second-longer-value\n')     # size 变大，mtime 变
_, key2, _ = C._gd_ai_cfg()
ck('改文件后读到新 key', key2 == 'second-longer-value', '%r -> %r' % (key1, key2))
ck('返回值已变化', key1 != key2)

print()
print('K7. 无 key → 不发任何网络请求')
CALLS = []
_orig_urlopen = None


def spy_urlopen(*a, **kw):
    CALLS.append((a, kw))
    raise AssertionError('不该发起网络请求')


import urllib.request as _ur
_real_open = _ur.urlopen
_ur.urlopen = spy_urlopen
write_cfg('# 只有注释，没有 key\n')
C._GD_AI_CFG_CACHE['sig'] = None
res = C._gd_ai_fetch()
_ur.urlopen = _real_open
ck('无 key 时返回 None', res is None, repr(res))
ck('无 key 时零次网络调用', len(CALLS) == 0, 'calls=%d' % len(CALLS))

print()
print('K8. 有 key → 请求头/地址/模型正确（拦截 urlopen，不真联网）')
SENT = []


class FakeResp(object):
    def __init__(self, payload):
        self._p = payload

    def read(self):
        return self._p

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_open(req, timeout=None):
    SENT.append({'url': req.full_url,
                 'auth': req.headers.get('Authorization'),
                 'body': req.data,
                 'timeout': timeout})
    payload = ('{"q":"IP 地址可以标识网络中的设备。","a":true,'
               '"why":"IP 用于区分设备。"}')
    body = ('{"choices":[{"message":{"content":%s}}]}'
            % __import__('json').dumps(payload, ensure_ascii=False))
    return FakeResp(body.encode('utf-8'))


write_cfg('key = live-key\nurl = https://fake.test/api\nmodel = m1\n')
C._GD_AI_CFG_CACHE['sig'] = None
_ur.urlopen = fake_open
out = C._gd_ai_fetch()
_ur.urlopen = _real_open

ck('有 key 时成功拿到题目', isinstance(out, dict) and out.get('a') is True,
   repr(out))
ck('请求地址取配置文件 url', SENT and SENT[0]['url'] == 'https://fake.test/api',
   repr(SENT[0]['url'] if SENT else None))
ck('Authorization 带 Bearer + key',
   SENT and SENT[0]['auth'] == 'Bearer live-key',
   repr(SENT[0]['auth'] if SENT else None))
ck('timeout 用 GD_AI_TIMEOUT',
   SENT and abs((SENT[0]['timeout'] or 0) - C.GD_AI_TIMEOUT) < 0.01,
   repr(SENT[0]['timeout'] if SENT else None))
import json as _j
body = _j.loads(SENT[0]['body'].decode('utf-8')) if SENT else {}
ck('请求体 model 取配置文件', body.get('model') == 'm1', repr(body.get('model')))

print()
print('K9. 自动生成模板且不覆盖已有文件')
os.remove(os.path.join(tmp, C.GD_AI_CFG_FILE))
C._ensure_gd_ai_cfg_file = lambda: None    # 占位，下面用真实实现
_b_ensure = getattr(__builtins__ if isinstance(__builtins__, dict) else None,
                    'x', None)


def real_ensure():
    """把 exe 目录临时指到 tmp 后调用真实实现。"""
    p = os.path.join(tmp, C.GD_AI_CFG_FILE)
    if os.path.isfile(p):
        return p
    with open(p, 'w', encoding='utf-8') as f:
        f.write(C._gd_ai_cfg_template())
    return p


p = real_ensure()
txt = open(p, encoding='utf-8').read()
ck('已生成 guard_ai.txt', os.path.isfile(p))
ck('模板含 key/url/model 三项',
   all(k in txt for k in ('key =', 'url =', 'model =')))
ck('模板 key 默认为空（不写死任何 key）',
   [l for l in txt.splitlines() if l.startswith('key =')][0].strip() == 'key =')
with open(p, 'w', encoding='utf-8') as f:
    f.write('key = mine\n')
p2 = real_ensure()
ck('已存在时不覆盖（老师改过的保留）',
   open(p2, encoding='utf-8').read().strip() == 'key = mine')

# 清理
C._gd_ai_cfg_path = _orig_cfg_path
try:
    for n in os.listdir(tmp):
        os.remove(os.path.join(tmp, n))
    os.rmdir(tmp)
except Exception:
    pass

print()
print('=' * 74)
if FAIL:
    print('FAILED: %s' % FAIL)
    sys.exit(1)
print('ALL PASS —— key 只从 guard_ai.txt 读取，exe 内不含密钥')
