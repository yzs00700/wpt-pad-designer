# 磁场示意特效修正 · 给 opencode 的提示词（2026-12-10）

> 直接复制本文件给 opencode 即可。
> 目标文件：`wpt-views-3.js`（轴截面 X–Z）、`wpt-views-4.js`（3D 视图）。
> 改完必须运行 `build-views.ps1` 重新内联，否则页面不生效。

---

## 1. 问题现状

- **轴截面 X–Z（`wpt-views-3.js` 约 175–208 行）**：
  TX 在 `Y(zTx)` 画 4 个椭圆、RX 在 `Y(zRx)` 画 4 个椭圆，各自围绕本侧线圈闭合。
  两组之间隔着气隙、互不相连 —— 这不是 TX→RX 的磁场，而是“两只独立线圈各自的局部磁场”。
- **3D（`wpt-views-4.js` `drawField`，约 315–374 行）**：
  `sideList = ['tx','rx']` 时，TX 在 `yc=-gap/2`、RX 在 `yc=+gap/2` 各画 8 条闭合环，同样是两组独立局部场。
- **闪电（`lightningGeom`，约 94 行起）**：
  30 股锯齿从 `y0=-gap/2` 到 `y1=+gap/2`，是“能量传输”装饰，**不是磁力线**；现在视觉上盖过了磁力线，容易被误认为磁场。

## 2. 物理上正确的形状

WPT 的 TX/RX 面对面时，磁力线应满足：

1. 从 TX 线圈内侧向上穿出 → 跨越气隙 → 进入 RX 线圈内侧向下；
2. 再沿两只线圈的**外侧**绕回 TX，形成**一个闭合回路**；
3. 因此轴截面里应看到：**左右各一组、共 4–5 个“竖长椭圆”**，
   - 圆心在 **z = 0（气隙中点）**，不是各自的线圈中心；
   - 竖直半轴要**同时覆盖 TX 与 RX 两片**（约 `gap/2 + stack + 余量`）；
   - 水平半轴从**内径**到**外径+余量**，把线圈截面包在环内；
   - 左右两组关于 x=0 镜像，但**每侧内部是嵌套的、不相交**。
4. 单侧模式（`side=tx` 或 `rx`）才回到“围绕本侧线圈”的闭合环。

## 3. 具体改法

### 3.1 轴截面（`wpt-views-3.js`）

把现有 `_fcols` 双组逻辑替换为：

```js
var _fside = d.side || 'both';
var _pair = _fside === 'both' || _fside === 'compare';
var _col = '#22d3ee';                 // 磁场统一色；如需区分极性可用渐变，但不要两组独立
var _cy, _rIn, _rOut, _halfH;
if (_pair) {
  _cy    = Y(0);                                    // 气隙中点
  _rIn   = (WcoilIn / 2) * sc;                      // 内径
  _rOut  = (Wcoil / 2 + 8) * sc;                    // 外径 + 余量
  _halfH = ((gap / 2) + stack + 6) * sc;            // 覆盖上下两片
} else {
  _cy    = Y(_fside === 'rx' ? zRx : zTx);
  _rIn   = (WcoilIn / 2) * sc;
  _rOut  = (Wcoil / 2 + 8) * sc;
  _halfH = (stack + 6) * sc;
}
for (var sgn = -1; sgn <= 1; sgn += 2) {
  for (var k = 0; k < 5; k++) {
    var t  = k / 4;
    var rx = _rIn + (_rOut - _rIn) * (0.45 + 0.55 * t);
    var ry = _halfH * (0.72 + 0.28 * t);
    var cx = sgn * ( (_rIn + _rOut) / 2 + (_rOut - _rIn) * 0.15 * t );
    out += '<ellipse class="fieldline" cx="' + (_cx0 + cx).toFixed(1) +
           '" cy="' + _cy.toFixed(1) +
           '" rx="' + rx.toFixed(1) + '" ry="' + ry.toFixed(1) +
           '" fill="none" stroke="' + _col + '" stroke-width="1.2" ' +
           'stroke-dasharray="4 6" opacity="' + (0.62 - k * 0.07).toFixed(2) + '"/>';
  }
}
```

要点：
- `pair` 时 `cy = Y(0)`，不再用 `Y(zTx)` / `Y(zRx)`。
- `ry` 必须 ≥ `gap/2 + stack`，保证椭圆跨过气隙。
- 左右 `sgn` 仍镜像，但**每侧 5 个嵌套椭圆**，不是每侧 4 个小圈。
- 删除原 `_fcols.forEach` 的双色双组逻辑。

### 3.2 3D（`wpt-views-4.js` `drawField`）

- `pair` 时只画**一组**：`yc = 0`，`span = (gap/2 + stack + 余量)`，`baseR = Rc`；
- 不再 `sideList = ['tx','rx']` 各画 8 条；
- 单侧模式保持 `yc = ±gap/2`；
- 颜色可用单色（青）或沿 y 轴从青到紫渐变，但**不要两组独立闭环**。

### 3.3 闪电

- 保留 `lightningGeom` 作为“能量传输”装饰；
- 建议降低不透明度（如 0.45）或移到磁力线之后绘制，避免与磁力线混为一谈；
- 不要用闪电代替磁力线。

## 4. 验收标准

1. **配对模式（TX+RX）轴截面**：
   - 左右各 5 个竖长椭圆，圆心在气隙中点；
   - 椭圆上缘高过 TX、下缘低于 RX；
   - 左右两组互不相交，中间无“两组各自闭合”的断层。
2. **配对模式 3D**：
   - 只有一组磁力线穿过两只线圈；不再出现“上 8 条 + 下 8 条”两组。
3. **单侧模式**：
   - 仍围绕本侧线圈闭合，形态合理。
4. **视觉**：
   - 磁力线与闪电可区分；
   - 黑/白/科技三种主题下都可见（不要只用深色）。
5. 改完 `build-views.ps1`，headless 加载无 JS 错误。

## 5. 不要做

- 不要用 FEM 真实场数据（当前只是示意，标注仍为“磁场示意”）。
- 不要把磁力线画成直线或单向箭头；必须是闭合回路。
- 不要删除闪电；它是独立的能量传输装饰。
- 不要改 `wpt_bridge*.py` 的求解逻辑。
