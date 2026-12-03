# v9.12 限时抢答机制 —— 实现规格（给实现者）

目标文件：`D:/小游戏/_src/common_patched_v2.py`（**只改这一个文件**，不要碰其它）
构建：`cd D:/小游戏/_work2 && python build_shim.py`（必须用 `C:/Users/myy/.conda/envs/py37/python.exe`）
测试：新建 `D:/小游戏/_work2/test_duel.py`，跑完贴结果。

## 背景（已完成的 v9.8~v9.11，别动它们）

- v9.8：到达终点后每累计打对 5 个字获得一次守护机会（机会可排队）。
  - 服务端 `_gd_begin/_gd_answer/_gd_pick/_gd_finish/_gd_tick/_gd_drop`，
    状态存 `self._fc_gd`（pid → {'st':..., 'queued':n, 'next_at':t, ...}），
    字数进度存 `self._fc_gd_chars`（pid → 0..4 的余数）。
  - 客户端 `TypingTracker.feed` 钩子：到达终点（`planes[pid]['p']=='d'`）时
    每个正确字发 `{'t':'guard_hits','n':1}`。
  - 服务端 `handle` 的 `guard_hits` 分支：`divmod(chars, CHARS_PER_ROLL)`，
    满的次数进 `st['queued']`，然后 `_gd_begin`。
- v9.10：获胜门槛可调（`server/win.txt`，比例或固定人数），服务端算好后随
  `state['need']` 下发，客户端 `team_need_label(n_all, done_n, need)` 用它。
- v9.11：起名敏感词过滤（`_name_is_blocked` / `BLOCK_WORDS`），重开按击落数蛇形均衡分队。

## 现状（重要：代码正处于半成品状态，需要你补完）

`_gd_begin` **已经被改成"报名"语义**：

```python
def _gd_begin(self, p, now):
    ...
    queued = int(st['queued']) - 1
    st.clear()
    if queued:
        st['queued'] = queued
    st.update({'st': 'waiting', 'signed': now})
    return True
```

但配套的对局制状态机还没写，所以**当前代码是坏的**（守护流程跑不通）。
你的任务就是把它补完。

## 新规则（用户 2026-11-27 明确确认）

1. **配对**：到达终点的人（`p.done` 且 `plane['ph']=='done'`）随机洗牌，
   两两配对，**必须不同队伍**。奇数时多出的人这轮不配对（轮空）。
2. **同题**：配对的两人看到**同一道题**。
3. **限时抢答**：10 秒窗口。两人同时看到题，先点「对/错」且**答对**的人赢。
   - 答错：这一方直接出局（不再抢），另一方继续在窗口内答题；
     窗口内另一方也没答对 → 双方都算失败，这一轮机会作废。
   - 窗口内没人答对 → 这一轮机会**直接作废**（用户明确选择「直接作废」，不退回排队）。
4. **赢家的奖励**（两项同时生效）：
   a. 把一架**已到达终点的敌方飞机**打回停机坪（沿用现有击落特效：`down` + 凶手名 + 弹道）。
      没有已到终点的敌机 → 这项跳过（不报错）。
   b. 让**最接近终点的友机**（同队、还没到终点、pos 最大且 < POS_DONE 的那架）
      **立刻抵达终点**。
      没有这样的友机 → 这项跳过。
5. **每答完一次题目需要重新连续打对 5 个字才有抢答机会**：
   答完（无论胜负）后，该学生的 `_fc_gd_chars[pid]` 清零，
   要重新打满 5 字才能再报名。**这是用户明确要求的**。

## 技术细节（已探测确认，照着做）

### 常量
- `RING_N = 100`（环上格数），`POS_DONE = 111`（终点），跑道是 `pos` 100..110。
- `CHARS_PER_ROLL = 5`（每 5 字一次机会）。
- 环上 `pos` 0..99，跑道 `pos` 100..110，终点 `POS_DONE=111`。

### 「最接近终点的友机」与「立刻抵达」
- 候选：同队、`not p.done`、`plane['ph']` 在 ('ring','runway')、`pos` 不为 None 且 `pos < POS_DONE`。
- 取 `pos` 最大的那架（最接近终点）。
- 抵达终点需要的步数 = 沿环线/跑道走到 `POS_DONE`。
  **必须用原版 `compute_move(pos, v, team=team)` 实测**，不要自己算：
  - 跑道段 pos 100..110：`v = 111 - pos` 正好到终点（pos=110 → v=1）。
  - 环上 pos 92 和 99：`v=12` 能一步冲到终点（path 形如 [100,101,...,111]）。
  - 其它环上位置：v=1..12 都到不了终点（会反弹回去）。
  - 实测命令（可复用）：
    ```python
    for v in range(1, 13):
        f, path = compute_move(pos, v, team=team)
        if f == POS_DONE: break
    ```
- 构造动画：参考现有击落回停机坪的写法
  （`common_patched_v2.py` 里 `_combo_strike` 里那段 `q.act = {'v':0,'stage':'move','segs':[main._seg('home', ...)]}`），
  用 `main._seg('step', from_pos, to_pos, fx, fy, tx, ty, C.STEP_MS)` 逐格构造，
  最后一格要带 `done` 标记（参考原版 server.py 的 `_apply_seg_end`：`if seg.get("done"): ... p.done = True`）。
  坐标用 `C.pos_coord(team, pos)`（原版函数名是 `pos_coord`，注意是下划线不是驼峰）。
  构造完把 `p.plane['ph']='done'`、`p.plane['pos']=POS_DONE` 的收尾交给
  原版 `_apply_seg_end` 处理（它会播报、判胜负），**不要自己重复判胜**。

### 服务端状态（挂 ServerCore 上，Player 有 __slots__ 不能加属性）
- `self._fc_gd`：pid → 学生状态。建议字段：
  - `st`: 'idle' | 'waiting'（已报名，等配对） | 'duel'（正在抢答） | 'done'（本轮结束）
  - `queued`: 还剩几次报名机会
  - `next_at`: 最早可再报名的时间戳（结果窗）
  - `duel`: 当前对局 id
- `self._fc_duels`：对局 id → 对局状态：
  - `a`, `b`: 两个 pid
  - `q`, `ans`, `why`: 题目与正确答案（**正确答案绝不下发给客户端**）
  - `deadline`: 抢答窗口截止时间（now + 10）
  - `winner`: 赢的 pid 或 None
  - `state`: 'loading' | 'open' | 'closed'
- `self._fc_gd_pending` / `_fc_gd_chars` 沿用现有。

### 协议（新增/改动消息）
- `gd_q`（已有）：发题目。**新增字段** `duel`（对局 id）、`opponent`（对手 {i,n,t}）、`left`（剩余秒）。
  抢答窗口 10 秒 → `left` 最大 10。
- `gd_ans`（已有）：学生点「对/错」。**服务端判定**：答对 → 该学生赢，结束对局；
  答错 → 该学生出局，对手继续（`left` 不变）。
  窗口内两人都没答对 → 对局结束，双方 `st='done'`，机会作废。
- `gd_end`（已有）：对局结束。**新增字段** `win`（1/0）、`why`（结果说明）、
  `reward`（奖励说明文本，如「击落 李四（红队）」）。
- 猜拳相关（`gd_rps` / `gd_pick`）**不再使用**，但**保留代码**不要删（避免破坏旧客户端兼容）。

### 客户端
- `_draw_guard_overlay` 的 `st == 'question'` 分支要改：显示对手名、10 秒倒计时（比原来更醒目的红色）、
  「先答对者获胜」提示。
- `_gd_client_event` 的 `question` 分支：点击「对/错」后应显示「已作答，等待对手…」之类状态
  （服务端会回 `gd_end`，所以本地先乐观置灰即可）。
- `gd_end` 的 result 界面要能显示奖励说明。

### 必须遵守的既有约定
- **所有新增逻辑都要包在 try/except 里**，`build_state` / `_gd_*` 外层已有大 try，
  出错是静默的 —— 你加的代码出错会让整个 state 消失（这是本项目最坑的地方）。
- `build_state` 里要把每个玩家的守护状态下发（现有 `st['gd']` 逻辑要扩展，
  至少包含 `st`、`left`、`opponent`；**不要下发 `ans`**）。
- 千万不要在客户端下发正确答案。
- `_fc_gd_drop`（离开终点作废）和 `_gd_tick`（超时检查）要适配新的对局状态：
  对局中任一方离开终点 → 该方出局。
- `reset_round` 里要清 `_fc_duels`。

### 测试要求
新建 `D:/小游戏/_work2/test_duel.py`，用 `build_shim.py` 的方式加载 shim 与真实 server 字节码
（照抄 `test_guard_server.py` 的开头），至少覆盖：
1. 配对：不同队才能配对；奇数时有人轮空。
2. 同题：双方收到的 `gd_q` 题目一致。
3. 限时：10 秒内答对 → 该方赢；对局结束且 `gd_end` 带 win=1。
4. 答错：答错方出局，窗口不重置；窗口内另一方答对 → 另一方赢。
5. 无人答对：窗口过后双方机会作废（`queued` 归零、不退回）。
6. 奖励 a：赢家把一架**已到终点的敌机**打回停机坪（`done` 变 False、`ph=='base'`）。
7. 奖励 b：赢家队里 pos 最大的友机抵达终点（`done` 变 True、`ph=='done'`）。
8. 答完要重新打 5 字才能再报名（`_fc_gd_chars` 清零）。
9. `state` 不泄露正确答案。
10. 边界：只有 1 人到终点、只有 1 队到终点、对局中有人掉线。

跑完把结果贴出来，并说明你改了哪些函数。
