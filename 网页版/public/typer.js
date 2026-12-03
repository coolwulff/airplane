/**
 * 打字判定。
 *
 * 设计取舍：文本永远是英文的（旧版就是这样），因为中文输入法会吞掉 keydown，
 * 学生打中文既慢又容易错。英文可直接用 keydown 拿字符。
 *
 * 判定完全在本地做「对不对」，只把「对了几个字」上报给服务端；
 * 服务端仍然会自己累计、判连击，客户端改不了分数。
 */
export class Typer {
  constructor(el) {
    this.el = el;
    this.text = '';
    this.pos = 0;
    this.spanCache = [];
    this.onHit = () => {};
    this.onTypo = () => {};
    this.onWrongChar = () => {};
    this.enabled = false;
  }

  setText(text) {
    if (this.text === text) return;
    this.text = text;
    this.pos = 0;
    this.render(true);
  }

  setEnabled(v) {
    this.enabled = v;
  }

  reset() {
    this.pos = 0;
    this.render(true);
  }

  /** 完整重绘（文本变化时才做，避免每帧创建上千个 span） */
  render(rebuild) {
    if (rebuild) {
      this.spanCache = [];
      const frag = document.createDocumentFragment();
      for (let i = 0; i < this.text.length; i++) {
        const s = document.createElement('span');
        s.className = 'ch';
        s.textContent = this.text[i] === ' ' ? '\u00a0' : this.text[i];
        frag.appendChild(s);
        this.spanCache.push(s);
      }
      this.el.innerHTML = '';
      this.el.appendChild(frag);
    }
    for (let i = 0; i < this.spanCache.length; i++) {
      const s = this.spanCache[i];
      if (i < this.pos) s.className = 'ch ok';
      else if (i === this.pos) s.className = 'ch cur';
      else s.className = 'ch';
    }
    // 让光标行一直可见（文本很长时滚动到当前字）
    const cur = this.spanCache[this.pos];
    if (cur && cur.scrollIntoView) {
      const box = this.el.getBoundingClientRect();
      const r = cur.getBoundingClientRect();
      if (r.top < box.top || r.bottom > box.bottom) cur.scrollIntoView({ block: 'nearest' });
    }
  }

  /** 收到一个可打印字符 */
  input(ch) {
    if (!this.enabled || this.pos >= this.text.length) return;
    if (ch === this.text[this.pos]) {
      this.spanCache[this.pos].className = 'ch ok';
      this.pos += 1;
      const nx = this.spanCache[this.pos];
      if (nx) nx.className = 'ch cur';
      this.onHit(1);
      // 打满一句就换句（换句由服务端 text 控制，这里只回卷到 0 继续打）
      if (this.pos >= this.text.length) {
        this.pos = 0;
        this.render(false);
      }
    } else {
      // 错字：打红闪一下，位置不前进
      const s = this.spanCache[this.pos];
      if (s) {
        s.className = 'ch bad';
        setTimeout(() => {
          if (this.pos < this.spanCache.length && this.spanCache[this.pos] === s) {
            s.className = 'ch cur';
          }
        }, 240);
      }
      this.onTypo(1);
    }
  }
}
