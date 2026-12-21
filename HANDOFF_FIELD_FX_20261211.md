# 轴截面电磁场特效 · 交接说明（2026-12-11）

> 给 opencode：请按本文把轴截面（X–Z）的磁场示意替换为定稿效果。
> 效果唯一权威来源：`EM_FIELD_PREVIEW_20261211.html`（可双击打开看动画，顶栏有"中段间距 / 端点外张"滑杆，仅调试用，正式代码用固定值 4 mm / 34 mm）。
> 改完必须运行 `build-views.ps1` 重新内联，否则页面不生效。

---

## 1. 涉及文件

| 文件 | 作用 |
|---|---|
| `EM_FIELD_PREVIEW_20261211.html` | 定稿效果（canvas 独立预览页），照它实现 |
| `wpt-views-3.js` **第 192–225 行** | 现有旧实现（每侧 5 个同心椭圆），**要被替换的块** |
| `build-views.ps1` | 把 `wpt-views-1..5.js` 拼成 `wpt-views.js` 并内联进 `wpt-pad-designer.html` |
| `wpt-pad-designer.html` | 含 `.fieldline` 的动画 CSS 与内联生成物；**内联块不要手改** |
| `wpt-views.js` | 生成物，不要手改 |

现有 CSS（`wpt-pad-designer.html` 第 768–770 行附近，保持不动或按第 4 节调整）：

```css
.fieldline{animation:fieldflow 1.8s linear infinite;filter:drop-shadow(0 0 3px rgba(34,211,238,.55))}
.xview:not(.simulating) .fieldline{display:none}
@keyframes fieldflow{to{stroke-dashoffset:-18}}
```

---

## 2. 效果规格

### 2.1 嵌套椭圆（保留思路，参数向预览对齐）

每侧 5 个、左右镜像、互不相交、竖长轴：

| 量 | 公式 |
|---|---|
| 内侧边 `inner_k` | `rIn - k*2`（mm，相邻内侧等小间距 2 mm） |
| 外侧边 `outer_k` | `rOut * (1 + 0.04k + 0.01k²)`（越外侧间距越大） |
| 水平半轴 `rx` | `(outer_k - inner_k)/2` |
| 中心 `cx` | `(outer_k + inner_k)/2`，右侧取 `+`，左侧取 `-` |
| 竖直半轴 `ry` | `max(halfH, 1.1*rx)`，`halfH = gap/2 + stack + 4` |
| 描边 | 深/科技 `#22d3ee`，浅色 `#0e7490`；线宽 1.2；虚线 6/9 |
| 透明度 | `0.5 - 0.055k` |
| 流动 | 左组与右组方向相反（参数取 `-t` 镜像）；速度约为旧实现的同量级 |

`rIn = WcoilIn/2`、`rOut = Wcoil/2 + 8`，均按 `sc` 换算成 px。

### 2.2 中心 6 根竖直流动线（本次新增，重点）

中间 2 根直线，每侧 2 根圆弧：**中段等间距收向中心、上下端外张贴线圈内缘**。

| 参数 | 值（mm） | 说明 |
|---|---|---|
| 长度 | `2 * ry_max` | 与最大椭圆长轴等高，`ry_max` = 最外椭圆的 ry |
| 中段间距 `w` | **4** | 中段位置 = ±2 / ±6 / ±10 |
| 端点外张 `end` | **34** | 正式代码用 `WcoilIn/2`（线圈内半径）代替常数 |
| 第二弧端点 | `0.65 * end` ≈ 22.1 | 与外弧联动 |
| 弧线 | 二次贝塞尔 | `ctrl = x0 - 2*sag*sign(x0)`，`sag = 端点 - 中段位置` |
| 箭头 | 沿切线 | 三角绕端点旋转 `atan2(dy,dx) + π/2`，外弧箭头向上+向外 |
| 亮点 | 每线 5 个 | 速度 `phase*0.45`（= 椭圆流速的一半，用户要求"流速减半"） |
| 虚线 | 5/7 | `offset = -phase*15` |
| 颜色 | `#22d3ee` | 与椭圆环**统一同色**（不再用青色+紫色双色），线宽 1.2，光晕 9 |

参数含义：`waistMM` 控制腰部等间距大小；`endMM` 控制张开量；两者在正式代码里建议保留为常量/可在 `VIEW` 里覆盖。

### 2.3 核心代码（从预览页原样摘出，canvas 版）

```js
/* 中心 6 根线：端点/中段位置 + 弯曲量 */
function centerSpecs(waistMM, endMM) {
  var w = waistMM, xo = endMM, xs = endMM * 0.65;
  var m1 = 0.5 * w, m2 = 1.5 * w, m3 = 2.5 * w;   /* 中段等间距 */
  return [
    { x: -xo, arc: true,  sag: xo - m3 },
    { x: -xs, arc: true,  sag: xs - m2 },
    { x: -m1, arc: false },
    { x:  m1, arc: false },
    { x:  xs, arc: true,  sag: xs - m2 },
    { x:  xo, arc: true,  sag: xo - m3 }
  ];
}

/* 单根线取点：t=0 底部，t=1 顶部 */
function centerPoint(sp, ryMax, t) {
  var z = -ryMax + 2 * ryMax * t;
  var x = sp.x;
  if (sp.arc) {
    var ctrl = sp.x - 2 * Math.sign(sp.x) * sp.sag;   /* 圆心在外侧 → 中段内收 */
    x = sp.x * (1-t)*(1-t) + ctrl * 2 * (1-t) * t + sp.x * t * t;
  }
  return [x, z];
}

/* 顶部箭头角度（屏幕坐标，y 向下） */
function arrowAngle(sp, ryMax) {
  var p1 = centerPoint(sp, ryMax, 1), p0 = centerPoint(sp, ryMax, 0.96);
  var dx = p1[0] - p0[0], dy = -(p1[1] - p0[1]);      /* 屏幕 y 反向 */
  return Math.atan2(dy, dx) + Math.PI / 2;            /* 三角默认朝上 */
}
```

亮点：`for m in 0..4: t = (phase*0.45 + m/5) % 1`，在 `centerPoint` 处画半径为 1.8 的圆。

---

## 3. 接入 `wpt-views-3.js` 的改法

该视图输出的是 **SVG 字符串**（不是 canvas），推荐用 SVG + CSS/SMIL，改动最小：

1. **删除**第 192–225 行旧的 `_fcols`/椭圆块，换成下面的生成逻辑。
2. **线**：每根线生成 `<path class="cfline" d="M … L …"/>`（用 `centerPoint` 取 60 个点，`sc` 换算 px）。
3. **箭头**：`<path class="cfarrow" d="M0,-7 L-3.4,1 L3.4,1 Z" transform="translate(px,py) rotate(deg)"/>`，`deg` 为上面的 `arrowAngle`（弧度转角度）。
4. **亮点**：SMIL 沿路径运动（WebView2/Chromium 支持）：

```html
<path id="cf0" class="cfline" d="…"/>
<circle r="1.8" class="cfdot">
  <animateMotion dur="3.2s" begin="-0.64s" repeatCount="indefinite">
    <mpath href="#cf0"/>
  </animateMotion>
</circle>
```

  每根线放 5 个圆，`begin` 依次 `-0.64s / -1.28s / -1.92s / -2.56s / 0s`（`dur/5` 偏移）。
5. **CSS**（放 `wpt-pad-designer.html`，与 `.fieldline` 并列）：

```css
.cfline{fill:none;stroke:#22d3ee;stroke-width:1.2;stroke-dasharray:5 7;
  animation:cfflow 3.6s linear infinite;filter:drop-shadow(0 0 4px rgba(34,211,238,.55))}
@keyframes cfflow{to{stroke-dashoffset:-12}}   /* 旧效果的一半速 */
.cfarrow{fill:#22d3ee}
.cfdot{fill:#22d3ee;filter:drop-shadow(0 0 4px rgba(34,211,238,.8))}
.xview:not(.simulating) .cfline,.xview:not(.simulating) .cfarrow,
.xview:not(.simulating) .cfdot{display:none}
```

  浅色主题时把 `#22d3ee` 换成 `#0e7490`（与椭圆 `_col` 的取法一致，保证整组同色）。
6. **只在配对模式显示**：`side === 'both' || 'compare'` 时才输出中心 6 根线；单侧（tx/rx）不输出。
7. `ry_max` 取最外椭圆的 `ry`（预览为 `max(halfH, 1.1*rx)`；若保留 views-3 现有 `ry = halfH*(0.90+0.025k)`，则用它第 5 个的 `ry` 作基准，保证"线高 = 最大椭圆长轴"）。

---

## 4. 显示时机 / 主题 / 速度

- 沿用 `.xview:not(.simulating)` 门控：只在仿真进行中显示（与旧 `.fieldline` 一致）。若希望空闲时也有淡示意，可另加低透明度静态副本，但默认不加。
- 三主题：**椭圆环与中心 6 线统一同色**——深色/科技用 `#22d3ee`（环上亮点和箭头也用同色，不再分青色/紫色两组）；浅色用 `#0e7490`。
- **流速**：用户明确要求"所有箭头动态流速减半"——中心线亮点/虚线速度为旧效果一半（预览里 `phase*0.45` vs 椭圆 `phase*0.9`；CSS 时长翻倍，3.6 s）。

---

## 5. 构建与自检

```powershell
powershell -ExecutionPolicy RemoteSigned -File build-views.ps1
```

然后：

1. `wpt-pad-designer.html`、`wpt-views.js` 内应出现 `cfline`（`Select-String cfline wpt-pad-designer.html`）。
2. 打开页面 → 进入仿真/对照组 → 控制台 0 error。
3. 三主题各截一张图对比（深色/浅色/科技）。
4. 单侧模式（仅 TX 或仅 RX）确认不出现中心 6 线。

---

## 6. 验收清单

- [ ] 中心 6 根线：中段等间距 4 mm（位置 ±2 / ±6 / ±10 mm）
- [ ] 6 根线长度 = 最大椭圆长轴（上下端与最大椭圆齐平）
- [ ] 最外弧端点外张到线圈内缘（≈`WcoilIn/2`），第二弧端点 = 最外弧 ×0.65
- [ ] 顶部箭头沿弧线切线倾斜（外弧向外、中间两根竖直）
- [ ] 中段收拢、上下张开，弧线互不相交
- [ ] 流速为旧效果的一半
- [ ] 仅配对模式显示；单侧模式隐藏
- [ ] 三种主题可见、0 console error

---

## 7. 不要做

- 不要改求解/桥接/AEDT 相关逻辑，不要动 `wpt_bridge*.py`。
- 不要删除 3D 视图里的闪电（`lightningGeom`），它是独立的能量装饰。
- 不要声称真实 FEM 场；标注仍是"磁场示意"。
- 不要手改 `wpt-views.js` / `wpt-pad-designer.html` 的内联块——改 `wpt-views-3.js` 后跑 `build-views.ps1`。

---

## 8. 备注

- 预览页里的滑杆（中段间距 / 端点外张）只是调试用；正式值：`waistMM = 4`、`endMM = WcoilIn/2`。
- 若后续想微调：`waistMM` 控制腰部疏密，`endMM` 控制张开量，`0.65` 控制第二弧与外弧的比例，`0.45` 控制流速。
