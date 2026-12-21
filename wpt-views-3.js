  /* ---------------------------------------------------------------- 2D section */
  function svgText(x, y, s, anchor, size, fill, weight) {
    var light = document.body.dataset.theme === 'light';
    return '<text x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" fill="' + (fill || (light ? '#52677c' : '#b8c9da')) + '" font-size="' + (size || 9) +
      '" font-family="-apple-system,\'Segoe UI\',\'PingFang SC\',\'Microsoft YaHei\',sans-serif" font-variant-numeric="tabular-nums" text-anchor="' + (anchor || 'start') + '"' +
      ' font-weight="' + (weight || 500) + '" style="paint-order:stroke" stroke="' + (light ? '#ffffff' : '#0f1419') + '" stroke-width="3" stroke-linejoin="round">' + s + '</text>';
  }
  function svgHead(x, y, ux, uy, color, s) {
    /* 方向标记统一为小圆点（所有 2D 箭头共用；不再画三角箭头） */
    s = s || 6.2;
    var r = Math.max(1.5, s * 0.40);
    return '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + r.toFixed(1) + '" fill="' + color + '" stroke="none"/>';
  }
  function svgArrow(x1, y1, x2, y2, color, w) {
    var dx = x2 - x1, dy = y2 - y1, m = Math.hypot(dx, dy) || 1, ux = dx / m, uy = dy / m;
    return '<line x1="' + x1.toFixed(1) + '" y1="' + y1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) +
      '" stroke="' + color + '" stroke-width="' + (w || 1.1) + '" stroke-linecap="round"/>' +
      svgHead(x1, y1, -ux, -uy, color) + svgHead(x2, y2, ux, uy, color);
  }
  function svgDimTicks(x1, y1, x2, y2, color, w) {
    /* 单侧视图：只画尺寸界线和端部短刻线，不画方向箭头 */
    var dx = x2 - x1, dy = y2 - y1, m = Math.hypot(dx, dy) || 1, ux = dx / m, uy = dy / m;
    var t = 4.0;
    function tick(x, y) {
      return '<line x1="' + (x - uy * t).toFixed(1) + '" y1="' + (y + ux * t).toFixed(1) +
        '" x2="' + (x + uy * t).toFixed(1) + '" y2="' + (y - ux * t).toFixed(1) +
        '" stroke="' + color + '" stroke-width="' + (w || 1.1) + '"/>';
    }
    return '<line x1="' + x1.toFixed(1) + '" y1="' + y1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) +
      '" stroke="' + color + '" stroke-width="' + (w || 1.1) + '"/>' + tick(x1, y1) + tick(x2, y2);
  }
  function svgVec(x1, y1, x2, y2, color, w) {
    var dx = x2 - x1, dy = y2 - y1, m = Math.hypot(dx, dy) || 1, ux = dx / m, uy = dy / m;
    return '<line x1="' + x1.toFixed(1) + '" y1="' + y1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) +
      '" stroke="' + color + '" stroke-width="' + (w || 1.1) + '" stroke-linecap="round"/>' +
      svgHead(x2, y2, ux, uy, color);
  }
  function pal2d() {
    if (document.body.dataset.theme === 'light') return {
      tx: '#52677c', tx2: '#6b8095', strong: '#1f3040', dim: '#5a7a99', warn: '#b87300',
      coil: '#b4682c', coil2: '#8a4a18', q: '#1f6fd6',
      shell: '#8fa9c4', shellLine: '#5c7894', fer: '#41535c', ferLine: '#10171c',
      alu: '#a9bac9', aluLine: '#5f7387', fin: '#8494a4', finLine: '#5c6c7c',
      ins: '#31443c', tim: '#6e8794', tile: '#7c958f'
    };
    return {
      tx: '#b8c9da', tx2: '#93a6b8', strong: '#e6edf5', dim: '#6f8fac', warn: '#f5b93b',
      coil: '#bf7c3f', coil2: '#e0a15c', q: '#4da3ff',
      shell: '#7d9ab8', shellLine: '#9db6cf', fer: '#41535c', ferLine: '#10171c',
      alu: '#b6c2ce', aluLine: '#596673', fin: '#9aa7b3', finLine: '#0d1218',
      ins: '#31443c', tim: '#6e8794', tile: '#9fb8b2'
    };
  }

  function renderSection(d) {
    if (d.side === 'rx' && d.rxLinked === false) d = d.rx;
    var svg = el('xsec'); if (!svg) return;
    var P = pal2d();
    var isRectShape = d.shape === 'sq' || d.shape === 'rect';
    var plateSq = plateShapeOf(d) === 'square';
    /* TX/RX 分侧：d.tx / d.rx 存在时各用各的几何，否则退回同一套 d */
    var dT = d.tx || d, dR = d.rx || d;
    function widthsOf(sd) {
      var ir = sd.shape === 'sq' || sd.shape === 'rect';
      var ps = plateShapeOf(sd) === 'square';
      return {
        coil: ir ? (+sd.geomLout || sd.OD) : sd.OD,
        coilIn: ir ? (+sd.geomLin || sd.ID) : sd.ID,
        fer: ps ? (+sd.DferL || sd.Dfer) : sd.Dfer,
        alu: ps ? (+sd.DaluL || sd.Dalu) : sd.Dalu,
        tim: ps ? (+sd.timL || sd.timD) : sd.timD,
        hous: ps ? (+sd.DhousL || sd.Dhous) : sd.Dhous
      };
    }
    var wT = widthsOf(dT), wR = widthsOf(dR);
    var Wcoil = isRectShape ? (+d.geomLout || d.OD) : d.OD;
    var WcoilIn = isRectShape ? (+d.geomLin || d.ID) : d.ID;
    var Wfer = plateSq ? (+d.DferL || d.Dfer) : d.Dfer;
    var Walu = plateSq ? (+d.DaluL || d.Dalu) : d.Dalu;
    var Wtim = plateSq ? (+d.timL || d.timD) : d.timD;
    var Whous = plateSq ? (+d.DhousL || d.Dhous) : d.Dhous;
    /* 用实际容器像素做 viewBox，使 1 单位 = 1 屏幕像素 —— 文字随分割条不再缩放，恒定大小 */
    var W = Math.max(280, svg.clientWidth || 368);
    var H = Math.max(150, svg.clientHeight || 204);
    svg.setAttribute('viewBox', '0 0 ' + W.toFixed(1) + ' ' + H.toFixed(1));
    var th = thickness(d), gap = d.gap, stack = d.stack;
    var pad = Math.max(Wcoil, Wfer, Walu, Wtim, Whous,
      d.side === 'tx' ? 0 : Math.max(wR.coil, wR.fer, wR.alu, wR.tim, wR.hous)) / 2 + 10;
    var pair = (d.side || 'both') === 'both' || d.side === 'compare';
    /* 单侧视图把单板居中：TX 线圈面在上、背板在下；RX 反之 */
    var maxStack = pair ? Math.max(dT.stack, dR.stack) : stack;
    var zTx = pair ? -gap / 2 : stack / 2;
    var zRx = pair ? gap / 2 : -stack / 2;
    var minX = Math.min(-pad, d.dx - pad), maxX = Math.max(pad, d.dx + pad);
    /* 磁场椭圆最长半轴可能超过叠层高度，viewBox 必须把它包进去，否则上下会被裁掉。 */
    var _fieldRIn = Math.max(4, WcoilIn / 2);
    var _fieldROut = Math.max(_fieldRIn + 6, Wcoil / 2 + 8);
    /* 椭圆长轴随间距增长：小间距时贴着间隙，间距增大长轴变长（外侧逐级略高） */
    var _fieldHalfH = pair ? (gap / 2 + maxStack * 0.55 + 2) : (stack + 2);
    var _fieldRyMax = _fieldHalfH * (1 + 0.045 * 4);
    var cxMm = (minX + maxX) / 2, Wmm = maxX - minX + 18;
    var Hmm = pair ? Math.max(2 * maxStack + gap + 10, 2 * _fieldRyMax + 8)
                   : Math.max(stack + 10, 2 * _fieldRyMax + 8);
    var sc = Math.min((W - 118) / Wmm, (H - 54) / Hmm);
    var cx = W / 2, cy = H / 2 - 2;
    function X(x) { return cx + (x - cxMm) * sc; }
    function Y(y) { return cy - y * sc; }
    function line(x1, y1, x2, y2, c, w, dash) {
      return '<line x1="' + X(x1).toFixed(1) + '" y1="' + Y(y1).toFixed(1) + '" x2="' + X(x2).toFixed(1) + '" y2="' + Y(y2).toFixed(1) +
        '" stroke="' + c + '" stroke-width="' + (w || 0.8) + '"' + (dash ? ' stroke-dasharray="' + dash + '"' : '') + '/>';
    }
    function rect(x0, x1, y0, y1, fill, stroke, sw, op, hatch) {
      var x = X(x0), y = Y(y1), w = Math.max(0.6, (x1 - x0) * sc), h = Math.max(1.2, (y1 - y0) * sc);
      return '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + w.toFixed(1) + '" height="' + h.toFixed(1) +
        '" fill="' + (hatch ? 'url(#' + hatch + ')' : fill) + '"' +
        (stroke ? ' stroke="' + stroke + '" stroke-width="' + (sw || 0.7) + '"' : '') +
        (op != null ? ' opacity="' + op + '"' : '') + '/>';
    }
    var local = [], cur = 0;
    TH_KEYS.forEach(function (k) { var t = th[k]; if (t > 0.001) { local.push({ k: k, a: cur, b: cur + t, t: t }); cur += t; } });
    function by(k) { for (var i = 0; i < local.length; i++) if (local[i].k === k) return local[i]; return null; }

    function layersOf(sd) {
      var t = thickness(sd), out = [], cur = 0;
      TH_KEYS.forEach(function (k) { var v = t[k]; if (v > 0.001) { out.push({ k: k, a: cur, b: cur + v, t: v }); cur += v; } });
      return out;
    }
    function drawCoil(side) {
      var sd = side === 'rx' ? dR : dT;
      var w = side === 'rx' ? wR : wT;
      var loc = layersOf(sd), L = null;
      for (var q = 0; q < loc.length; q++) if (loc[q].k === 'coil') { L = loc[q]; break; }
      if (!L) return '';
      var y0 = side === 'tx' ? zTx - L.b : zRx + L.a;
      var y1 = side === 'tx' ? zTx - L.a : zRx + L.b;
      var N = Math.max(1, Math.round(sd.N)), i, s = '';
      if (sd.shape === 'dd') {
        var Ro = sd.OD / 2, pitch = (Ro - sd.ID / 2) / N, cw = Math.max(0.55, pitch * 0.62);
        s += rect(-Ro, Ro, y0, y1, '#1a232c', '#0b1015', 0.6);
        for (i = 0; i < N; i++) {
          var r = Ro - (i + 0.5) * pitch;
          s += rect(r - cw / 2, r + cw / 2, y0 + 0.35, y1 - 0.35, '#bf7c3f', '#e0a15c', 0.45);
          s += rect(-r - cw / 2, -r + cw / 2, y0 + 0.35, y1 - 0.35, '#bf7c3f', '#e0a15c', 0.45);
        }
        s += rect(-N * cw / 2, N * cw / 2, y0 + 0.35, y1 - 0.35, P.coil, P.coil2, 0.45);
        for (i = 0; i <= N; i++) s += line(-N * cw / 2 + i * cw, y0 + 0.35, -N * cw / 2 + i * cw, y1 - 0.35, P.coil2, 0.35);
        return s;
      }
      var sdRect = sd.shape === 'sq' || sd.shape === 'rect';
      var outHalf = sdRect ? w.coil / 2 : sd.OD / 2;
      var inHalf = sdRect ? w.coilIn / 2 : sd.ID / 2;
      var Nn = Math.max(1, Math.round(sd.N));
      var pitchAvail = Math.max(0.25, (outHalf - inHalf) / Nn);
      var tight = (+sd.bundleOD > 0 ? +sd.bundleOD : pitchAvail * 0.7) + (+sd.turnIns > 0 ? +sd.turnIns : 0.2);
      var pitch = Math.max(0.25, Math.min(tight, pitchAvail));
      var cw = Math.max(0.35, Math.min(+sd.bundleOD > 0 ? +sd.bundleOD : pitch * 0.7, pitch * 0.98));
      s += rect(-outHalf, -inHalf, y0, y1, P.fer, P.ferLine, 0.6);
      s += rect(inHalf, outHalf, y0, y1, P.fer, P.ferLine, 0.6);
      for (i = 0; i < Nn; i++) {
        var h = outHalf - cw / 2 - i * pitch;
        if (h <= inHalf - cw * 0.35) break;
        s += rect(h - cw / 2, h + cw / 2, y0 + 0.3, y1 - 0.3, P.coil, P.coil2, 0.45);
        s += rect(-h - cw / 2, -h + cw / 2, y0 + 0.3, y1 - 0.3, P.coil, P.coil2, 0.45);
      }
      return s;
    }

    function drawPad(side, inner) {
      var sd = side === 'rx' ? dR : dT;
      var w = side === 'rx' ? wR : wT;
      var loc = layersOf(sd), stk = sd.stack;
      var s = '';
      function yr(l) { return side === 'tx' ? [zTx - l.b, zTx - l.a] : [zRx + l.a, zRx + l.b]; }
      var wallW = 1.5, ys = side === 'tx' ? [zTx - stk, zTx] : [zRx, zRx + stk];
      if (sd.shellOn !== false) {
        s += rect(-w.hous / 2, -w.hous / 2 + wallW, ys[0], ys[1], P.shell, P.shellLine, 0.5, 0.32);
        s += rect(w.hous / 2 - wallW, w.hous / 2, ys[0], ys[1], P.shell, P.shellLine, 0.5, 0.32);
      }
      for (var i = loc.length - 1; i >= 0; i--) {
        var l = loc[i], y = yr(l), k = l.k;
        if (k === 'fin') {
          if (sd.aluOn === false) continue;
          /* 剖切面取在中心筋上：X–Z 截面内是一整条贯通筋，而不是一排筋的端面 */
          s += rect(-w.alu / 2, w.alu / 2, y[0], y[1], '#9aa7b3', '#0d1218', 0.6);
          s += line(-w.alu / 2, (y[0] + y[1]) / 2, w.alu / 2, (y[0] + y[1]) / 2, '#6c7a87', 0.5);
          s += line(-w.alu / 2, y[0], w.alu / 2, y[0], '#c3ced8', 0.55);
        } else if (k === 'alu') {
          if (sd.aluOn === false) continue;
          s += rect(-w.alu / 2, w.alu / 2, y[0], y[1], P.alu, P.aluLine, 0.5, 0.95, 'hatchAlu');
        } else if (k === 'tim') {
          if (sd.ferOn === false || sd.timOn === false) continue;
          s += rect(-w.tim / 2, w.tim / 2, y[0], y[1], P.tim, P.aluLine, 0.4);
        } else if (k === 'fer') {
          if (sd.ferOn === false) continue;
          s += rect(-w.fer / 2, w.fer / 2, y[0], y[1], P.fer, P.ferLine, 0.5, 0.95, 'hatchFer');
          var nt = Math.max(1, Math.ceil(w.fer / Math.max(20, sd.tile || 100)));
          for (var j = 1; j < nt; j++) {
            var xx = -w.fer / 2 + j * w.fer / nt;
            s += line(xx, y[0] + 0.1, xx, y[1] - 0.1, '#0b1015', 0.8);
          }
        } else if (k === 'ins') {
          if (sd.ferOn === false || sd.insOn === false) continue;
          s += rect(-w.fer / 2, w.fer / 2, y[0], y[1], P.ins, P.ferLine, 0.35);
        } else if (k === 'shell') {
          if (sd.shellOn === false) continue;
          s += rect(-w.hous / 2, w.hous / 2, y[0], y[1], P.shell, P.shellLine, 0.55, 0.24);
          var ey = side === 'tx' ? y[1] : y[0];
          s += line(-w.hous / 2, ey, w.hous / 2, ey, P.shellLine, 0.9);
        }
      }
      s += drawCoil(side);
      return s;
    }

    var out = '';
    out += '<defs>' +
      '<pattern id="hatchAlu" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">' +
      '<rect x="-10" y="-10" width="26" height="26" fill="' + P.alu + '"/>' +
      '<line x1="0" y1="0" x2="0" y2="6" stroke="#ffffff" stroke-opacity="0.13" stroke-width="0.8"/></pattern>' +
      '<pattern id="hatchFer" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">' +
      '<rect x="-10" y="-10" width="25" height="25" fill="' + P.fer + '"/>' +
      '<line x1="0" y1="0" x2="0" y2="5" stroke="' + P.tile + '" stroke-opacity="0.10" stroke-width="0.8"/></pattern>' +
      '</defs>';
    out += line(minX - 8, 0, maxX + 8, 0, '#40505f', 0.7, '5 5');
    out += drawPad(d.side === 'rx' ? 'rx' : 'tx');
    if (pair) {
      var rxcx = (d.dx || 0) * sc;
      var pivot = 'translate(' + rxcx.toFixed(1) + ',0) rotate(' + (-d.tilt).toFixed(3) + ' ' + X(0).toFixed(1) + ' ' + Y(gap / 2).toFixed(1) + ')';
      out += '<g transform="' + pivot + '">' + drawPad('rx') + '</g>';
    }

    /* 磁场示意（按 HANDOFF_FIELD_FX_20261211.md 定稿）：
       每侧 5 个竖长椭圆：内侧边逐级内移 2 mm，外侧边按 1+0.04k+0.01k² 递增；
       配对模式再画中心 6 根竖直流动线（中段 ±2/±6/±10 mm，端点外张到 WcoilIn/2），
       单侧模式只画椭圆，不画中心线。 */
    if (window.WPT_FIELD !== false) {
      var _fside = d.side || 'both';
      var _pair = _fside === 'both' || _fside === 'compare';
      var _light = document.body.dataset.theme === 'light';
      /* 椭圆环、中心 6 线、箭头、亮点统一用同一个颜色，不再分色 */
      var _fieldCol = _light ? '#0e7490' : '#22d3ee';
      var _centerZm = _pair ? 0 : (_fside === 'rx' ? zRx : zTx);
      var _cy = Y(_centerZm);
      var _cx0 = X(0);
      var _loops = [], _k, _sgn;
      for (_k = 0; _k < 5; _k++) {
        var _inner = Math.max(1, _fieldRIn - _k * 2);
        var _outer = _fieldROut * (1 + 0.04 * _k + 0.01 * _k * _k);
        var _rx = Math.max(1, (_outer - _inner) / 2);
        var _cx = (_outer + _inner) / 2;
        var _ry = _fieldHalfH * (1 + 0.045 * _k);
        _loops.push({ rx: _rx, cx: _cx, ry: _ry, k: _k });
      }
      for (_sgn = -1; _sgn <= 1; _sgn += 2) {
        for (_k = 0; _k < 5; _k++) {
          var _L = _loops[_k];
          out += '<ellipse class="fieldline' + (_sgn < 0 ? ' rev' : '') + '" cx="' +
            (_cx0 + _sgn * _L.cx * sc).toFixed(1) + '" cy="' + _cy.toFixed(1) +
            '" rx="' + (_L.rx * sc).toFixed(1) + '" ry="' + (_L.ry * sc).toFixed(1) +
            '" fill="none" stroke="' + _fieldCol + '" stroke-width="1.2" stroke-dasharray="6 9" opacity="0.5"/>';
        }
      }
      /* 单侧 TX/RX 与双侧 TX+RX 都画中心 6 线；单侧以本侧板中心为基准。 */
      {
        var _waist = 4;                       /* 正式值：中段等间距 4 mm */
        var _end = Math.max(6, WcoilIn / 2);  /* 正式值：端点外张到线圈内缘 */
        var _xs = _end * 0.65;
        var _m1 = 0.5 * _waist, _m2 = 1.5 * _waist, _m3 = 2.5 * _waist;
        var _specs = [
          { x: -_end, arc: true, sag: _end - _m3 },
          { x: -_xs, arc: true, sag: _xs - _m2 },
          { x: -_m1, arc: false },
          { x: _m1, arc: false },
          { x: _xs, arc: true, sag: _xs - _m2 },
          { x: _end, arc: true, sag: _end - _m3 }
        ];
        var _ryMax = pair ? (gap / 2 + Math.min(maxStack, 8) * 0.4) : (stack * 0.9 + 1);
        for (var _i = 0; _i < _specs.length; _i++) {
          var _sp = _specs[_i];
          var _ctrl = _sp.arc ? _sp.x - 2 * (_sp.x < 0 ? -1 : 1) * _sp.sag : _sp.x;
          var _pts = [];
          var _ptAt = function (t) {
            var z = _centerZm + (-_ryMax + 2 * _ryMax * t);
            var x = _sp.arc
              ? _sp.x * (1 - t) * (1 - t) + _ctrl * 2 * (1 - t) * t + _sp.x * t * t
              : _sp.x;
            return [x, z];
          };
          for (var _q = 0; _q <= 60; _q++) {
            var _p = _ptAt(_q / 60);
            _pts.push((_q ? 'L' : 'M') + X(_p[0]).toFixed(1) + ' ' + Y(_p[1]).toFixed(1));
          }
          var _top = _ptAt(1), _prev = _ptAt(0.96);
          var _dx = X(_top[0]) - X(_prev[0]);
          var _dy = Y(_top[1]) - Y(_prev[1]);
          var _deg = (Math.atan2(_dy, _dx) + Math.PI / 2) * 180 / Math.PI;
          out += '<path id="cf' + _i + '" class="cfline" fill="none" d="' + _pts.join(' ') +
            '" stroke="' + _fieldCol + '"/>';
          /* 方向标记统一为小圆点（不再用三角箭头） */
          out += '<circle class="cfdot" cx="' + X(_top[0]).toFixed(1) + '" cy="' + Y(_top[1]).toFixed(1) +
            '" r="2.2" fill="' + _fieldCol + '"/>';
          for (var _m = 0; _m < 5; _m++) {
            var _begin = _m === 4 ? '0s' : (-0.72 * (_m + 1)).toFixed(2) + 's';
            out += '<circle class="cfdot" r="1.8" fill="' + _fieldCol + '">' +
              '<animateMotion dur="3.6s" begin="' + _begin + '" repeatCount="indefinite">' +
              '<mpath href="#cf' + _i + '"/></animateMotion></circle>';
          }
        }
      }
    }

    if (VIEW.dims && pair) {
      /* 充电方向：TX、RX 各自一段短箭头（不贯穿），放到视图外侧（右缘） */
      var vx = W - 20;
      var yTx0 = Y(-gap / 2), yTx1 = Y(-gap / 4), yRx0 = Y(gap / 4), yRx1 = Y(gap / 2);
      out += '<line x1="' + vx.toFixed(1) + '" y1="' + yTx0.toFixed(1) + '" x2="' + vx.toFixed(1) +
        '" y2="' + yTx1.toFixed(1) + '" stroke="#19e08a" stroke-width="0.8" stroke-linecap="round"/>';
      out += svgHead(vx, yTx1, 0, -1, '#19e08a', 3.1);
      out += svgText(vx - 6, (yTx0 + yTx1) / 2 + 3, 'TX', 'end', 8, '#19e08a');
      out += '<line x1="' + vx.toFixed(1) + '" y1="' + yRx0.toFixed(1) + '" x2="' + vx.toFixed(1) +
        '" y2="' + yRx1.toFixed(1) + '" stroke="#19e08a" stroke-width="0.8" stroke-linecap="round"/>';
      out += svgHead(vx, yRx1, 0, -1, '#19e08a', 3.1);
      out += svgText(vx - 6, (yRx0 + yRx1) / 2 + 3, 'RX', 'end', 8, '#19e08a');
    }

    if (VIEW.dims) {
      var cDim = P.dim, cOff = P.warn;
      var xr = maxX + 10, xl = minX - 12;
      if (pair) {
        out += svgArrow(X(xr), Y(-gap / 2), X(xr), Y(gap / 2), cDim);
        /* 尺寸文字放线左侧，右侧留给外侧的 TX→RX 箭头 */
        out += svgText(X(xr) - 7, Y(0) + 4, 'Z ' + d.gap, 'end', 9, P.tx);
        out += line(maxX + 1, -gap / 2, xr + 1.5, -gap / 2, cDim, 0.55, '3 3');
        out += line(maxX + 1, gap / 2, xr + 1.5, gap / 2, cDim, 0.55, '3 3');
      }
      var ya = pair ? -gap / 2 : stack / 2;
      var yb = pair ? (-gap / 2 - stack) : -stack / 2;
      out += pair ? svgArrow(X(xl), Y(ya), X(xl), Y(yb), cDim)
                  : svgDimTicks(X(xl), Y(ya), X(xl), Y(yb), cDim);
      out += svgText(X(xl) - 7, Y((ya + yb) / 2) + 4, '单板 ' + fmt(stack, 1), 'end', 9, P.tx);
      var yd = pair ? (-gap / 2 - stack - 10) : (-stack / 2 - 10);
      var dimTxt;
      if (pair) {
        /* 组合/对比：标注整板叠层的外壳、磁板与铝板包络 */
        out += line(-Whous / 2, yd, Whous / 2, yd, cDim, 0.6, '4 3');
        out += line(-Whous / 2, yd - 2, -Whous / 2, yd + 2, cDim, 0.8);
        out += line(Whous / 2, yd - 2, Whous / 2, yd + 2, cDim, 0.8);
        out += line(-Wfer / 2, yd - 1.5, -Wfer / 2, yd + 1.5, cDim, 0.55);
        out += line(Wfer / 2, yd - 1.5, Wfer / 2, yd + 1.5, cDim, 0.55);
        /* 板件按 plateShapeOf 决定 L×W 或 Ø；线圈仍按线圈形状 */
        var plateCn = (d.aluMetal === false) ? '板材' : '铝板';
        var plateDimTxt = plateSq
          ? (Whous.toFixed(0) + '×' + (+d.Dhous || 0).toFixed(0) + ' 外壳 · ' +
             Wfer.toFixed(0) + '×' + (+d.Dfer || 0).toFixed(0) + ' 磁板 · ' +
             Walu.toFixed(0) + '×' + (+d.Dalu || 0).toFixed(0) + ' ' + plateCn)
          : ('Ø' + d.Dhous + ' 外壳 · Ø' + d.Dfer + ' 磁板 · Ø' + d.Dalu + ' ' + (d.aluMetal === false ? '板材' : '铝板/散热器'));
        dimTxt = (d.shape === 'dd' || isRectShape)
          ? ((isRectShape ? (d.geomLout + '×' + d.geomWout + ' 线圈') : (d.ddL + '×' + d.ddW + ' 线圈')) + ' · ' + plateDimTxt)
          : plateDimTxt;
        if (d.rxLinked === false) {
          var label = function (sd) {
            return (sd.shape === 'circ' ? 'Ø' + sd.OD : sd.geomLout + '×' + sd.geomWout) + ' / ' + sd.N + ' 匝';
          };
          dimTxt = 'TX ' + label(dT) + ' · RX ' + label(dR);
        }
        dimTxt += ' · 总高 ' + fmt(dT.stack + dR.stack + gap, 1);
      } else {
        /* 单侧：只标该侧线圈本体，不混入外壳/磁板/铝板参数 */
        var halfCoilDim = (d.shape === 'dd' ? (+d.ddL || Wcoil) : Wcoil) / 2;
        out += line(-halfCoilDim, yd, halfCoilDim, yd, cDim, 0.6, '4 3');
        out += line(-halfCoilDim, yd - 2, -halfCoilDim, yd + 2, cDim, 0.8);
        out += line(halfCoilDim, yd - 2, halfCoilDim, yd + 2, cDim, 0.8);
        if (!isRectShape && d.shape !== 'dd') {
          out += line(-WcoilIn / 2, yd - 1.5, -WcoilIn / 2, yd + 1.5, cDim, 0.55);
          out += line(WcoilIn / 2, yd - 1.5, WcoilIn / 2, yd + 1.5, cDim, 0.55);
        }
        if (d.shape === 'dd') dimTxt = d.ddL + '×' + d.ddW + ' 线圈';
        else if (isRectShape) dimTxt = d.geomLout + '×' + d.geomWout + ' 线圈 · 内窗 ' + d.geomLin.toFixed(1) + '×' + d.geomWin.toFixed(1);
        else dimTxt = 'Ø' + d.OD + ' / Ø' + d.ID.toFixed(1) + ' 线圈';
        dimTxt += ' · ' + d.N + ' 匝 · 束径 ' + (+d.bundleOD || 0).toFixed(2) + ' mm · 高 ' + (+d.coilH || 0).toFixed(2) + ' mm';
      }
      /* 视图下方不再显示尺寸文字（按需求移除） */
      if (pair && (Math.abs(d.dx) > 0.05 || Math.abs(d.dy) > 0.05)) {
        out += svgArrow(X(0), Y(0), X(d.dx), Y(0), cOff);
        out += svgText(X(d.dx / 2), Y(0) - 7, 'δx ' + fmt(d.dx, 0) + ' mm', 'middle', 9, cOff);
      }
      /* 标题已在面板头部显示，截面内不再重复“上：RX 接收板 / 截面：X–Z 平面”。 */
      if (pair && Math.abs(d.dy) > 0.05) out += svgText(8, 14, 'Y 向偏心 ' + fmt(d.dy, 0) + ' mm（垂直纸面）', 'start', 9.5, P.warn);
      if (pair && d.tilt > 0.01) {
        out += line(d.dx - Whous / 2, gap / 2, d.dx + Whous / 2, gap / 2, '#a08a55', 0.6, '4 3');
        out += svgText(X(d.dx + Whous / 2) - 4, Y(gap / 2) - 5, '倾斜 ' + fmt(d.tilt, 1) + '°', 'end', 9, P.warn);
      }
    }
    svg.innerHTML = out;
    var sl = el('xsecScale'); if (sl) sl.textContent = '1 mm ≈ ' + sc.toFixed(2) + ' px';
  }

  /* ---------------------------------------------------------------- 2D plan */
  function dPathPlan(r, side, gap, rot) {
    var h = Math.sqrt(Math.max(0.01, r * r - gap * gap / 4));
    var a0 = Math.atan2(h, gap / 2), seg = 36, p = [], i, a, x, z;
    for (i = 0; i <= seg; i++) {
      a = -a0 + 2 * a0 * i / seg;
      x = side * r * Math.cos(a);
      z = r * Math.sin(a);
      p.push(rot ? [z, x] : [x, z]);
    }
    return p;
  }
  function renderPlan(d) {
    if (d.side === 'rx' && d.rxLinked === false) d = d.rx;
    var svg = el('xplan'); if (!svg) return;
    var P = pal2d();
    /* viewBox=实际容器像素：1 单位=1 屏幕像素，文字随分割条不再缩放 */
    var W = Math.max(280, svg.clientWidth || 322);
    var H = Math.max(150, svg.clientHeight || 204);
    svg.setAttribute('viewBox', '0 0 ' + W.toFixed(1) + ' ' + H.toFixed(1));
    var isDD = d.shape === 'dd';
    var isRect = d.shape === 'rect';
    var Lc = isDD ? (d.ddL || d.OD) : (isRect ? d.geomLout : d.OD);
    var Wc = isDD ? (d.ddW || d.OD) : (isRect ? d.geomWout : d.OD);
    var delta = isDD ? Math.max(0, Lc - Wc) : 0;
    var nonRound=isRect||d.shape==='sq';
    var dx = +d.dx || 0, dy = +d.dy || 0;
    var pside = d.side || 'both';
    var pairPlan = pside === 'both' || pside === 'compare';
    /* 单侧视图只有一块板：RX 放在原点，偏心只用于组合视图 */
    var rxX = pairPlan ? dx : 0, rxY = pairPlan ? dy : 0;
    var rx = pairPlan && d.rxLinked === false ? d.rx : d;
    function extent(sd, long) {
      var rect = sd.shape === 'rect' || sd.shape === 'sq';
      var coil = rect ? (long ? sd.geomLout : sd.geomWout) : sd.OD;
      var useL = long && plateShapeOf(sd) === 'square';
      return Math.max(coil, useL ? sd.DhousL : sd.Dhous, useL ? sd.DferL : sd.Dfer, useL ? sd.DaluL : sd.Dalu) / 2;
    }
    var txL=extent(d,true), txW=extent(d,false), rxL=extent(rx,true), rxW=extent(rx,false);
    var minX = Math.min(-txL, rxX - rxL), maxX = Math.max(txL, rxX + rxL);
    var minY = Math.min(-txW, rxY - rxW), maxY = Math.max(txW, rxY + rxW);
    var cxMm = (minX + maxX) / 2, cyMm = (minY + maxY) / 2;
    var Wmm = maxX - minX + 26, Hmm = maxY - minY + 26;
    var sc = Math.min((W - 46) / Wmm, (H - 58) / Hmm) * 0.96;
    var cx = W / 2, cy = H / 2;
    function X(x) { return cx + (x - cxMm) * sc; }
    function Y(y) { return cy - (y - cyMm) * sc; }
    function rectSvg(cmX, cmY, w, h, r, attrs) {
      return '<rect x="' + X(cmX - w / 2).toFixed(1) + '" y="' + Y(cmY + h / 2).toFixed(1) +
        '" width="' + (w * sc).toFixed(1) + '" height="' + (h * sc).toFixed(1) +
        '" rx="' + Math.max(0.5, r * sc).toFixed(1) + '" ' + attrs + '/>';
    }
    function padSvg(size, cmX, cmY, attrs, sd) {
      if (isDD) {
        var w = size + delta;
        return rectSvg(cmX, cmY, w, size, Math.min(size * 0.5, w * 0.12), attrs);
      }
      if (nonRound && (!sd || sd.shape !== 'circ')) {
        var isHousing=Math.abs(size-d.Dhous)<0.5, isFerrite=Math.abs(size-d.Dfer)<0.5;
        var baseW=isHousing?d.Dhous:(isFerrite?d.Dfer:d.Dalu);
        var baseL=isHousing?(d.DhousL||d.Dhous):(isFerrite?(d.DferL||d.Dfer):(d.DaluL||d.Dalu));
        var ratio=size/Math.max(baseW,1), rw=baseL*ratio, rh=baseW*ratio;
        return rectSvg(cmX,cmY,rw,rh,Math.min(rh*0.12,rh/2),attrs);
      }
      return '<circle cx="' + X(cmX).toFixed(1) + '" cy="' + Y(cmY).toFixed(1) + '" r="' + (size / 2 * sc).toFixed(1) + '" ' + attrs + '/>';
    }
    function padPlateSvg(size, cmX, cmY, attrs, sizeL, sd) {
      var d = sd || basePad;
      if (d.ferShape === 'square') {
        var w = Math.max(2, +size || 0), l = Math.max(w, +sizeL || w);
        return rectSvg(cmX, cmY, l, w, Math.min(Math.max(0, d.ferR || 0), w / 2), attrs);
      }
      if (d.ferShape === 'round') {
        return '<circle cx="' + X(cmX).toFixed(1) + '" cy="' + Y(cmY).toFixed(1) + '" r="' + (size / 2 * sc).toFixed(1) + '" ' + attrs + '/>';
      }
      return padSvg(size, cmX, cmY, attrs);
    }
    var basePad = d, out = '', i;
    out += '<defs><clipPath id="clipTX">' + padPlateSvg(d.Dfer, 0, 0, '', d.DferL || d.Dfer) + '</clipPath></defs>';
    if(d.shellOn!==false) out += padPlateSvg(d.Dhous, 0, 0, 'fill="rgba(86,168,255,.045)" stroke="' + P.shellLine + '" stroke-width="1.1"', d.DhousL || d.Dhous);
    if(d.ferOn!==false){
      out += padPlateSvg(d.Dfer, 0, 0, 'fill="none" stroke="' + P.ferLine + '" stroke-width="0.7" stroke-dasharray="3 3"', d.DferL || d.Dfer);
      var fL = d.DferL || d.Dfer, fW = d.Dfer;
      var nX = Math.max(1, Math.ceil(fL / Math.max(20, d.tile || 100)));
      var nZ = Math.max(1, Math.ceil(fW / Math.max(20, d.tile || 100)));
      for (i = 1; i < nX; i++) {
        var xx = -fL / 2 + i * fL / nX;
        out += '<line x1="' + X(xx).toFixed(1) + '" y1="' + Y(-fW / 2).toFixed(1) + '" x2="' + X(xx).toFixed(1) + '" y2="' + Y(fW / 2).toFixed(1) + '" stroke="' + P.tile + '" stroke-opacity=".22" stroke-width="0.7" clip-path="url(#clipTX)"/>';
      }
      for (i = 1; i < nZ; i++) {
        var zz = -fW / 2 + i * fW / nZ;
        out += '<line x1="' + X(-fL / 2).toFixed(1) + '" y1="' + Y(zz).toFixed(1) + '" x2="' + X(fL / 2).toFixed(1) + '" y2="' + Y(zz).toFixed(1) + '" stroke="' + P.tile + '" stroke-opacity=".22" stroke-width="0.7" clip-path="url(#clipTX)"/>';
      }
    }
    var ddType = d.ddType || 'dd', nC = Math.max(2, Math.round(d.N / 2));
    function rectSpiralSvg(w0, d0, cmX, cmY, color, dash, op, innerRatio) {
      var inner = Math.max(4, Math.min(w0, d0) * (innerRatio || 0.16));
      var step = Math.max(1, (Math.min(w0, d0) - inner) / 2 / nC);
      for (var k = 0; k < nC; k++) {
        var w = w0 - 2 * k * step, h = d0 - 2 * k * step;
        if (w < 5 || h < 5) break;
        out += rectSvg(cmX, cmY, w, h, Math.min(h * 0.48, w * 0.22),
          'fill="none" stroke="' + color + '" stroke-width="' + (k === 0 ? 0.9 : 0.55) +
          '" stroke-opacity="' + (op == null ? (k === 0 ? 0.9 : 0.45) : op) + '"' +
          (dash ? ' stroke-dasharray="' + dash + '"' : ''));
      }
    }
    if (isDD) {
      var gapC = Math.max(2, Lc * 0.03);
      if (ddType === 'bp') {
        /* 与 3D 同参数：等节距、7 匝/圈（按束径+匝间绝缘） */
        var bpW3 = Math.max(0.8, +d.copperEqD || +d.bundleOD || 4);
        var bpP3 = Math.max(bpW3 * 1.02, (+d.bundleOD || bpW3) + (+d.turnIns || 0.2));
        var nt3 = (window.bpTurnsFor ? window.bpTurnsFor(d) : nC) || nC;
        var aO3 = Lc / 2 - bpW3 / 2, bO3 = Wc / 2 - bpW3 / 2;
        var aI3 = aO3 - (nt3 - 1) * bpP3, bI3 = bO3 - (nt3 - 1) * bpP3;
        var aiO3 = aI3 - bpP3, biO3 = bI3 - bpP3;
        var aiI3 = aiO3 - (nt3 - 1) * bpP3, biI3 = biO3 - (nt3 - 1) * bpP3;
        for (var kb = 0; kb < nt3; kb++) {
          var aoK = aO3 - kb * bpP3, boK = bO3 - kb * bpP3;
          if (aoK < 5 || boK < 5) break;
          out += rectSvg(0, 0, 2 * aoK, 2 * boK, Math.min(boK * 0.35, 12),
            'fill="none" stroke="' + P.coil + '" stroke-width="' + (kb === 0 ? 0.95 : 0.55) +
            '" stroke-opacity="' + (kb === 0 ? 0.95 : 0.5) + '"');
        }
        for (var kc = 0; kc < nt3; kc++) {
          var aioK = aiO3 - kc * bpP3, bioK = biO3 - kc * bpP3;
          if (aioK < 5 || bioK < 5) break;
          out += rectSvg(0, 0, 2 * aioK, 2 * bioK, Math.min(bioK * 0.35, 12),
            'fill="none" stroke="' + P.coil2 + '" stroke-width="0.55" stroke-opacity="0.65" stroke-dasharray="4 2"');
        }
        out += svgText(X(0), Y(0) + 3, 'BP 双极 · 等节距', 'middle', 9, P.coil);
        out += svgArrow(X(-Lc * 0.28), Y(Wc * 0.56), X(Lc * 0.28), Y(Wc * 0.56), P.coil, 1);
        out += svgArrow(X(Lc * 0.28), Y(-Wc * 0.56), X(-Lc * 0.28), Y(-Wc * 0.56), P.coil2, 1);
      } else if (ddType === 'ddq') {
        var wC = (Lc - gapC) / 2, dC = Wc * 0.52, cxo = gapC / 2 + wC / 2;
        rectSpiralSvg(wC, dC, cxo, 0, P.coil);
        rectSpiralSvg(wC, dC, -cxo, 0, P.coil);
        var wQ = Lc * 0.52, dQ = (Wc - gapC) / 2, czo = gapC / 2 + dQ / 2;
        rectSpiralSvg(wQ, dQ, 0, czo, P.q, '2 2', 0.8);
        rectSpiralSvg(wQ, dQ, 0, -czo, P.q, '2 2', 0.8);
        out += svgText(X(-cxo), Y(0) + 3, 'D1', 'middle', 9, P.coil);
        out += svgText(X(cxo), Y(0) + 3, 'D2', 'middle', 9, P.coil);
        out += svgText(X(0), Y(czo) + 3, 'Q·2F', 'middle', 9, P.q);
        out += svgText(X(0), Y(-czo) + 3, 'Q·2F', 'middle', 9, P.q);
      } else {
        var wD = (Lc - gapC) / 2, dD = Wc * 0.80, cxd = gapC / 2 + wD / 2;
        rectSpiralSvg(wD, dD, cxd, 0, P.coil);
        rectSpiralSvg(wD, dD, -cxd, 0, P.coil);
        out += svgText(X(-cxd), Y(0) + 3, 'D1', 'middle', 9, P.coil);
        out += svgText(X(cxd), Y(0) + 3, 'D2', 'middle', 9, P.coil);
        out += svgArrow(X(-Lc * 0.28), Y(Wc * 0.62), X(-Lc * 0.08), Y(Wc * 0.62), P.coil, 1);
        out += svgArrow(X(Lc * 0.08), Y(Wc * 0.62), X(Lc * 0.28), Y(Wc * 0.62), P.coil, 1);
      }
    } else {
      function drawWinding(d, x, y, color, dash) {
        var nonRound = d.shape === 'rect' || d.shape === 'sq';
        var nonRoundW = nonRound ? (+d.geomLout || d.OD) : d.OD;
        var nonRoundH = nonRound ? (+d.geomWout || d.OD) : d.OD;
        var inW2 = nonRound ? (+d.geomLin || d.ID) : d.ID;
        var inH2 = nonRound ? (+d.geomWin || d.ID) : d.ID;
        var Nn = Math.max(1, Math.round(d.N));
        var pitchAvail = nonRound ? Math.min((nonRoundW - inW2) / 2 / Nn, (nonRoundH - inH2) / 2 / Nn) : (d.OD - d.ID) / 2 / Nn;
        var tightP = (+d.bundleOD > 0 ? +d.bundleOD : Math.max(0.8, pitchAvail * 0.7)) + (+d.turnIns > 0 ? +d.turnIns : 0.2);
        var pitchP = Math.max(0.2, Math.min(tightP, Math.max(0.2, pitchAvail)));
        var cwMm = Math.max(0.2, Math.min(+d.bundleOD > 0 ? +d.bundleOD : pitchP * 0.7, pitchP * 0.98));
        var swPx = Math.max(0.5, Math.min(3.2, cwMm * sc));
        /* 示意图按节距留缝，避免 Litz 外径接近节距时螺旋被看成同心圆 */
        var swPxTrace = Math.max(0.55, Math.min(2.8, Math.min(cwMm, pitchP * 0.58) * sc));
        if (nonRound && !dash) {
          /* 中间空心窗口：evenodd 填充外框并挖掉内窗，明确“中间是空的” */
          var winPath = 'M' + X(-nonRoundW / 2).toFixed(1) + ',' + Y(nonRoundH / 2).toFixed(1) +
            ' H' + X(nonRoundW / 2).toFixed(1) + ' V' + Y(-nonRoundH / 2).toFixed(1) + ' H' + X(-nonRoundW / 2).toFixed(1) + ' Z' +
            ' M' + X(-inW2 / 2).toFixed(1) + ',' + Y(inH2 / 2).toFixed(1) +
            ' H' + X(inW2 / 2).toFixed(1) + ' V' + Y(-inH2 / 2).toFixed(1) + ' H' + X(-inW2 / 2).toFixed(1) + ' Z';
          out += '<path d="' + winPath + '" fill-rule="evenodd" fill="rgba(8,12,16,.30)" stroke="none"/>';
          out += rectSvg(0, 0, inW2, inH2, Math.min(inH2 * 0.12, inH2 / 2), 'fill="none" stroke="' + P.tx2 + '" stroke-width="0.8" stroke-dasharray="4 3" stroke-opacity=".75"');
          out += svgText(X(0), Y(0) + 13, '空心内窗 ' + (+d.geomLin).toFixed(1) + '×' + (+d.geomWin).toFixed(1), 'middle', 8.5, P.tx2);
        }
        /* 平面螺旋：一条连续走线从外圈绕到内圈，替代同心圆/同心矩形 */
        function spiralPathSvg(wOut, hOut, wIn, hIn, turns, round, ox, oy) {
          var steps = Math.max(160, Math.ceil(turns * 84));
          var expo = round ? 1 : 0.38;             /* 指数越小，矩形边越直、角越圆 */
          var pts = [];
          ox = ox || 0; oy = oy || 0;
          for (var s = 0; s <= steps; s++) {
            var t = s / steps;
            var ang = Math.PI / 2 + t * 2 * Math.PI * turns;
            var w = wOut - (wOut - wIn) * t, h = hOut - (hOut - hIn) * t;
            var co = Math.cos(ang), si = Math.sin(ang);
            var sx = Math.sign(co) * Math.pow(Math.abs(co), expo);
            var sy = Math.sign(si) * Math.pow(Math.abs(si), expo);
            pts.push(X(sx * w / 2 + ox).toFixed(1) + ',' + Y(sy * h / 2 + oy).toFixed(1));
          }
          return 'M' + pts.join('L');
        }
        var outerW = nonRound ? (nonRoundW - cwMm) : (d.OD - cwMm);
        var outerH = nonRound ? (nonRoundH - cwMm) : (d.OD - cwMm);
        var innerW = nonRound ? Math.max(cwMm, inW2 + cwMm) : Math.max(cwMm, d.ID + cwMm);
        var innerH = nonRound ? Math.max(cwMm, inH2 + cwMm) : Math.max(cwMm, d.ID + cwMm);
        function drawSpiral(ox, oy, color, dash) {
          if (outerW > innerW + 0.5 && outerH > innerH + 0.5) {
            out += '<path d="' + spiralPathSvg(outerW, outerH, innerW, innerH, Nn, !nonRound, ox, oy) +
              '" fill="none" stroke="' + color + '" stroke-width="' + swPxTrace +
              '" stroke-opacity=".96" stroke-linecap="round" stroke-linejoin="round"' +
              (dash ? ' stroke-dasharray="' + dash + '"' : '') + '/>';
          } else {
            var rrMid = (d.OD + d.ID) / 4;
            out += '<circle cx="' + X(ox).toFixed(1) + '" cy="' + Y(oy).toFixed(1) + '" r="' + (rrMid * sc).toFixed(1) +
              '" fill="none" stroke="' + color + '" stroke-width="' + swPxTrace + '"/>';
          }
          var leadTopY = nonRound ? (nonRoundH / 2 - cwMm / 2) : (d.OD / 2 - cwMm / 2);
          out += '<line x1="' + X(ox).toFixed(1) + '" y1="' + Y(oy + leadTopY).toFixed(1) + '" x2="' + X(ox).toFixed(1) + '" y2="' + Y(oy + leadTopY + 5).toFixed(1) + '" stroke="' + color + '" stroke-width="' + swPxTrace + '"/>';
          var leadInY = nonRound ? (inH2 / 2 + cwMm / 2) : (d.ID / 2 + cwMm / 2);
          out += '<line x1="' + X(ox).toFixed(1) + '" y1="' + Y(oy + leadInY).toFixed(1) + '" x2="' + X(ox).toFixed(1) + '" y2="' + Y(oy + leadInY - 5).toFixed(1) + '" stroke="' + color + '" stroke-width="' + swPxTrace + '" stroke-dasharray="2 1.4"/>';
          out += '<circle cx="' + X(ox).toFixed(1) + '" cy="' + Y(oy + leadInY - 5).toFixed(1) + '" r="1.5" fill="' + color + '"/>';
          out += '<circle cx="' + X(ox).toFixed(1) + '" cy="' + Y(oy + leadTopY).toFixed(1) + '" r="' + (swPxTrace * 0.5).toFixed(1) + '" fill="' + color + '"/>';
          out += '<circle cx="' + X(ox).toFixed(1) + '" cy="' + Y(oy + leadInY).toFixed(1) + '" r="' + (swPxTrace * 0.5).toFixed(1) + '" fill="' + color + '"/>';
        }
        drawSpiral(x, y, color, dash);
      }
      drawWinding(d, 0, 0, P.coil, '');
      if (pside === 'compare' || (pairPlan && d.rxLinked === false)) {
        drawWinding(rx, rxX, rxY, P.coil2, '4 2');
      }
    }
    if (pairPlan) {
      if (rx.shellOn !== false) out += padPlateSvg(rx.Dhous, rxX, rxY, 'fill="rgba(245,185,59,.055)" stroke="#f5b93b" stroke-width="1.1" stroke-dasharray="6 4"', rx.DhousL || rx.Dhous, rx);
      if (rx !== d && rx.ferOn !== false) out += padPlateSvg(rx.Dfer, rxX, rxY, 'fill="none" stroke="#f5b93b" stroke-width=".7" stroke-dasharray="3 3"', rx.DferL || rx.Dfer, rx);
      var attrs = 'fill="none" stroke="#f5b93b" stroke-width="0.55" stroke-opacity=".55" stroke-dasharray="3 3"';
      if (rx.shape === 'rect' || rx.shape === 'sq') {
        out += rectSvg(rxX, rxY, rx.geomLout, rx.geomWout, rx.geomWout * 0.12, attrs);
      } else {
        out += padSvg(isDD ? rx.ddW : rx.OD, rxX, rxY, attrs, rx);
      }
    }
    out += '<line x1="' + (X(0) - 6).toFixed(1) + '" y1="' + Y(0).toFixed(1) + '" x2="' + (X(0) + 6).toFixed(1) + '" y2="' + Y(0).toFixed(1) + '" stroke="' + P.strong + '" stroke-width="1"/>';
    out += '<line x1="' + X(0).toFixed(1) + '" y1="' + (Y(0) - 6).toFixed(1) + '" x2="' + X(0).toFixed(1) + '" y2="' + (Y(0) + 6).toFixed(1) + '" stroke="' + P.strong + '" stroke-width="1"/>';
    out += '<line x1="' + (X(rxX) - 6).toFixed(1) + '" y1="' + Y(rxY).toFixed(1) + '" x2="' + (X(rxX) + 6).toFixed(1) + '" y2="' + Y(rxY).toFixed(1) + '" stroke="' + P.warn + '" stroke-width="1"/>';
    out += '<line x1="' + X(rxX).toFixed(1) + '" y1="' + (Y(rxY) - 6).toFixed(1) + '" x2="' + X(rxX).toFixed(1) + '" y2="' + (Y(rxY) + 6).toFixed(1) + '" stroke="' + P.warn + '" stroke-width="1"/>';
    if (pairPlan && Math.hypot(dx, dy) > 0.5) {
      out += svgArrow(X(0), Y(0), X(dx), Y(dy), P.warn, 1.2);
      out += svgText((X(0) + X(dx)) / 2 + 4, (Y(0) + Y(dy)) / 2 - 7, 'δ ' + fmt(Math.hypot(dx, dy), 0) + ' mm', 'start', 9, P.warn);
    }
    out += svgText(X(0), 17, pside === 'tx' ? 'TX 发射板（单侧）' : pside === 'rx' ? 'RX 接收板（单侧）' : pside === 'compare' ? 'TX / RX 对比（TX 实线 / RX 虚线）' : 'TX 发射板（实线） / RX 接收板（虚线）', 'middle', 9, P.tx2);
    out += '<g transform="translate(18,' + (H - 44) + ')"><line x1="0" y1="0" x2="20" y2="0" stroke="#e05d5d" stroke-width="1.2"/><line x1="0" y1="0" x2="0" y2="-20" stroke="#19e08a" stroke-width="1.2"/><text x="24" y="4" fill="#e05d5d" font-size="9">X</text><text x="-3" y="-24" fill="#19e08a" font-size="9">Y</text></g>';
    svg.innerHTML = out;
    var sl = el('xplanScale'); if (sl) sl.textContent = '1 mm ≈ ' + sc.toFixed(2) + ' px';
  }

