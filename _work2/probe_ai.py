# -*- coding: utf-8 -*-
"""火山方舟 AI 出题原型验证：确认 prompt 能让模型稳定返回 JSON 判断题。"""
import json
import os
import urllib.request
import time

API = 'https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions'
# key 不硬编码：从 teacher 端 guard_ai.txt 读取（该文件已加入 .gitignore，不会上传）
KEY = ''
for _line in open(os.path.join(os.path.dirname(__file__), '..', 'server', 'guard_ai.txt'),
                  encoding='utf-8-sig', errors='ignore'):
    if _line.strip().lower().startswith('key='):
        KEY = _line.strip().split('=', 1)[1].strip()
        break
MODEL = 'doubao-seed-2.0-mini'

SYS = (
    '你是初中信息科技老师，为学生出「网络知识」判断题。'
    '只输出一个 JSON 对象，不要任何解释、不要 markdown 代码块。'
    '格式：{"q":"题干（不超过 40 字，一句陈述句）","a":true 或 false，"why":"一句话解释（不超过 30 字）"}'
    '题干必须是可判断对错的陈述句，不要用反问句，不要出现「以下哪个」这类选择句式。'
    '范围限定在中小学信息科技课程里的网络常识：IP 地址、域名、路由器、交换机、'
    'WiFi、带宽、协议、网线、局域网、上网安全、防火墙、密码、云存储、浏览器等。'
    '难度适合七年级学生，题意直白，不要挖坑。'
    '真假各约一半，随机决定。'
)


def ask(n, timeout=8):
    body = {
        'model': MODEL,
        'messages': [
            {'role': 'system', 'content': SYS},
            {'role': 'user', 'content': '出一道判断题。第 %d 道。' % n},
        ],
        'max_tokens': 300,
        'temperature': 0.9,
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json',
                 'Authorization': 'Bearer ' + KEY},
        method='POST',
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode('utf-8')
    el = time.time() - t0
    j = json.loads(raw)
    c = j['choices'][0]['message'].get('content', '')
    return el, c


print('=' * 70)
for i in range(1, 6):
    try:
        el, c = ask(i)
        print('[%d] %.2fs  raw=%r' % (i, el, c))
        # 尝试提取 JSON
        s = c.strip()
        if s.startswith('```'):
            s = s.split('```')[1]
            if s.startswith('json'):
                s = s[4:]
            s = s.strip()
        try:
            o = json.loads(s)
            ok = isinstance(o.get('q'), str) and isinstance(o.get('a'), bool)
            print('    -> JSON ok=%s q=%r a=%r why=%r' %
                  (ok, o.get('q'), o.get('a'), o.get('why')))
        except Exception as e:
            print('    -> JSON 解析失败: %s' % e)
    except Exception as e:
        print('[%d] 请求失败: %r' % (i, e))
print('=' * 70)
