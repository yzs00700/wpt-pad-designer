/* WPT Pad Designer thermal payload builder.
 * Source file: build_payload.py inlines this into wpt-pad-designer.html.
 * Keep this function pure: no DOM access, no global state.
 */
(function (global) {
  'use strict';

  function build(d, L, opts) {
    d = d || {};
    L = L || {};
    opts = opts || {};
    var src = opts.src || '3D';
    var fullModel = !!opts.fullModel;
    var radiation = !!opts.radiation;
    var contactR = (opts.contactR == null) ? 0 : +opts.contactR;
    if (!isFinite(contactR)) contactR = 0;
    var baseHtc = (opts.baseHtc == null) ? 10 : +opts.baseHtc;
    if (!isFinite(baseHtc) || baseHtc <= 0) baseHtc = 10;
    return {
      OD: d.OD, ID: d.ID, shape: d.shape,
      structureType: d.structureType, coilShape: d.coilShape,
      arrayLayout: d.arrayLayout, arrayCount: d.arrayCount, arrayPitch: d.arrayPitch,
      arrayOverlap: d.arrayOverlap, arrayPlaneGap: d.arrayPlaneGap, arrayActiveTx: d.arrayActiveTx,
      geomLout: d.geomLout || 0, geomWout: d.geomWout || 0,
      geomLin: d.geomLin || 0, geomWin: d.geomWin || 0,
      gap: d.gap, Dfer: d.Dfer, DferL: d.DferL, Dalu: d.Dalu, DaluL: d.DaluL,
      timD: d.timD, timL: d.timL, tf: d.tf, ta: d.ta,
      tim: d.tim, timK: d.timK, ins: d.ins, coilH: d.coilH,
      ferShape: d.ferShape, ferR: d.ferR,
      fer_id: d.ferMatId, fer_name: d.ferName, fer_k: d.ferK, fer_rho: d.ferRho, fer_cp: d.ferCp,
      fer_source: d.ferSource, fer_origin: d.ferOrigin,
      aluMat: d.aluMat, alu_name: d.aluName, alu_k: d.aluK, alu_rho: d.aluRho, alu_cp: d.aluCp, alu_source: d.aluSource, alu_origin: d.aluOrigin,
      insMat: d.insMat, ins_name: d.insName, ins_k: d.insK, ins_rho: d.insRho, ins_cp: d.insCp, ins_source: d.insSource, ins_origin: d.insOrigin,
      timMat: d.timMat, tim_name: d.timName, tim_k: d.timK, tim_rho: d.timRho, tim_cp: d.timCp, tim_source: d.timSource, tim_origin: d.timOrigin,
      shellMat: d.shellMat, shell_name: d.shellName, shell_k: d.shellK, shell_rho: d.shellRho, shell_cp: d.shellCp, shell_source: d.shellSource, shell_origin: d.shellOrigin,
      aluType: d.aluType, finH: d.finH, finW: d.finW, finPitch: d.finP,
      areaFactor: d.finFactor, baseHtc: baseHtc,
      insOn: !!d.insOn, timOn: !!d.timOn, ferOn: !!d.ferOn, aluOn: !!d.aluOn,
      cool: d.cool, fan: d.fan, fanQ: d.fanQ, hEff: d.hEff, htcCalibrated: !!opts.htcCalibrated,
      loss_coil: L.coil, loss_coil_rx: L.coilRx, loss_alu: L.alu, loss_fer: L.fer,
      loss_src: L.src,
      meshType: opts.meshType,
      fullModel: fullModel ? 1 : 0,
      contactR: contactR,
      contactRSource: opts.contactRSource || 'equiv',
      meshIndependent: !!opts.meshIndependent,
      kCurveProvided: !!opts.kCurveProvided,
      radiation: radiation ? 1 : 0,
      ambient: d.amb,
      label: 'live_' + String(src).toLowerCase()
    };
  }

  function losses(d, opts) {
    d = d || {};
    opts = opts || {};
    var f3 = opts.fem3d, f2 = opts.fem, srcMap = {};
    var coil, coilRx, alu, fer;
    if (f2 && f2.stranded_loss_tx != null) {
      coil = f2.stranded_loss_tx; srcMap.coil = '2D Litz TX';
    } else {
      coil = d.Pcu || 0; srcMap.coil = '解析 Pcu';
    }
    if (f2 && f2.stranded_loss_rx != null) {
      coilRx = f2.stranded_loss_rx; srcMap.coilRx = '2D Litz RX';
    } else {
      coilRx = coil; srcMap.coilRx = 'TX 对称假设';
    }
    if (f3 && f3.alu_loss != null) {
      alu = f3.alu_loss; srcMap.alu = '3D alu_loss';
    } else if (f2 && f2.alu_loss_total != null) {
      alu = f2.alu_loss_total / 2; srcMap.alu = '2D 铝损/2';
    } else {
      alu = d.Peddy || 0; srcMap.alu = '解析 Peddy';
    }
    if (f2 && Array.isArray(f2.core_loss_total_range_W) && f2.core_loss_total_range_W.length) {
      fer = (+f2.core_loss_total_range_W[0] + +f2.core_loss_total_range_W[1]) / 4;
      srcMap.fer = '2D 铁损中值/2';
    } else {
      fer = (d.Pcore || 0) / 2; srcMap.fer = '解析 Pcore/2';
    }
    return {
      coil: Math.max(0, +coil || 0),
      coilRx: Math.max(0, +coilRx || 0),
      alu: Math.max(0, +alu || 0),
      fer: Math.max(0, +fer || 0),
      src: srcMap
    };
  }

  function build3d(d, ov, opts) {
    d = d || {};
    ov = ov || {};
    opts = opts || {};
    var p = {
      shape: d.shape, ddType: d.ddType, ddL: d.ddL, ddW: d.ddW, OD: d.OD, ID: d.ID,
      structureType: d.structureType, coilShape: d.coilShape,
      arrayLayout: d.arrayLayout, arrayCount: d.arrayCount, arrayPitch: d.arrayPitch,
      arrayOverlap: d.arrayOverlap, arrayPlaneGap: d.arrayPlaneGap, arrayActiveTx: d.arrayActiveTx,
      side: d.side || 'both',
      dx: +(d.dx || 0), dy: +(d.dy || 0), tilt: +(d.tilt || 0),
      geomLout: d.geomLout, geomWout: d.geomWout, geomLin: d.geomLin, geomWin: d.geomWin,
      N: d.N, gap: d.gap, freq: d.freq, tf: d.tf, ta: d.ta,
      Dfer: d.Dfer, DferL: d.DferL, Dalu: d.Dalu, DaluL: d.DaluL,
      timD: d.timD, timL: d.timL, aluType: d.aluType,
      ferOn: d.ferOn, aluOn: d.aluOn, timOn: d.timOn, insOn: d.insOn, shellOn: d.shellOn,
      ferShape: d.ferShape, ferMode: d.ferMode, ferR: d.ferR,
      ins: Math.max(0.01, d.ins), tim: Math.max(0.01, d.tim),
      ferMu: d.mu0, aluSig: d.aluSig, coilH: d.coilH, tile: d.tile, gapTile: d.gapTile,
      copperEqD: d.copperEqD, bundleOD: d.bundleOD, lead_mm: d.leadLen, leadExit: d.leadExit,
      regionMode: opts.regionMode || 'fast'
    };
    for (var k in ov) {
      if (ov[k] != null) p[k] = ov[k];
    }
    p.rx = (d.rxLinked === false && d.rx) ? pickRx3d(d.rx) : null;
    return p;
  }

  function pickRx3d(rx) {
    if (!rx) return null;
    return {
      shape: rx.shape, OD: rx.OD, ID: rx.ID, N: rx.N, tf: rx.tf, ta: rx.ta,
      Dfer: rx.Dfer, DferL: rx.DferL, Dalu: rx.Dalu, DaluL: rx.DaluL,
      timD: rx.timD, timL: rx.timL, aluType: rx.aluType,
      ferShape: rx.ferShape, ferMode: rx.ferMode, ferR: rx.ferR,
      tile: rx.tile, gapTile: rx.gapTile, coilH: rx.coilH, aluSig: rx.aluSig,
      ins: Math.max(0.01, rx.ins), tim: Math.max(0.01, rx.tim),
      ferMu: rx.mu0, ferName: rx.ferName,
      copperEqD: rx.copperEqD, bundleOD: rx.bundleOD, lead_mm: rx.leadLen
    };
  }

  function pickRx2d(rx) {
    if (!rx) return null;
    return {
      shape: rx.shape, OD: rx.OD, ID: rx.ID, N: rx.N, tf: rx.tf, ta: rx.ta,
      Dfer: rx.Dfer, DferL: rx.DferL, Dalu: rx.Dalu, DaluL: rx.DaluL,
      timD: rx.timD, timL: rx.timL, aluType: rx.aluType,
      ferShape: rx.ferShape, ferMode: rx.ferMode, ferR: rx.ferR,
      tile: rx.tile, gapTile: rx.gapTile, coilH: rx.coilH, aluSig: rx.aluSig,
      ins: Math.max(0.01, rx.ins), tim: Math.max(0.01, rx.tim),
      litzN: rx.nStr, litzD: rx.litzD, litzTwist: rx.litzTwist, litzFill: rx.litzFill,
      turnIns: rx.turnIns, explicitTurns: rx.explicitTurns,
      ferMu: rx.mu0, ferName: rx.ferName, lead_mm: rx.leadLen
    };
  }

  function solve2d(d, itx, irx, ptx, prx, extra, opts) {
    d = d || {};
    extra = extra || {};
    opts = opts || {};
    return Object.assign({
      OD: d.OD, ID: d.ID, N: d.N, gap: d.gap, freq: d.freq, tf: d.tf, ta: d.ta, P: d.P,
      Dfer: d.Dfer, DferL: d.DferL, Dalu: d.Dalu, DaluL: d.DaluL,
      timD: d.timD, timL: d.timL, aluType: d.aluType,
      ferMu: d.mu0, ferName: d.ferName, shape: d.shape,
      ferShape: d.ferShape, ferMode: d.ferMode, ferR: d.ferR,
      tile: d.tile, gapTile: d.gapTile, coilH: d.coilH, aluSig: d.aluSig,
      ins: Math.max(0.01, d.ins), tim: Math.max(0.01, d.tim),
      dx: d.dx, dy: d.dy, delta: d.delta,
      litzN: d.nStr, litzD: d.litzD, litzTwist: d.litzTwist, litzFill: d.litzFill,
      turnIns: d.turnIns, explicitTurns: d.explicitTurns,
      lead_mm: d.leadLen, leadExit: d.leadExit,
      I_tx: itx, I_rx: irx, phase_tx: ptx, phase_rx: prx,
      aluName: d.aluName, L0: d.L, M0: d.M, k0: d.k,
      rx: (d.rxLinked === false && d.rx) ? pickRx2d(d.rx) : null,
      projectName: opts.projectName || 'WPT'
    }, extra);
  }

  function predicted(part, r) {
    if (!r) return null;
    var full = !!r.full_model;
    var mx = function (a, b) {
      if (a == null && b == null) return null;
      return Math.max(a == null ? -Infinity : +a, b == null ? -Infinity : +b);
    };
    switch (part) {
      case 'coil': return full ? mx(r.coil_tx_max_C, r.coil_rx_max_C) : (r.coil_max_C != null ? +r.coil_max_C : null);
      case 'coil_tx': return r.coil_tx_max_C != null ? +r.coil_tx_max_C : (r.coil_max_C != null ? +r.coil_max_C : null);
      case 'coil_rx': return r.coil_rx_max_C != null ? +r.coil_rx_max_C : null;
      case 'ferrite': return full ? mx(r.ferrite_tx_max_C, r.ferrite_rx_max_C) : (r.ferrite_max_C != null ? +r.ferrite_max_C : null);
      case 'ferrite_tx': return r.ferrite_tx_max_C != null ? +r.ferrite_tx_max_C : (r.ferrite_max_C != null ? +r.ferrite_max_C : null);
      case 'ferrite_rx': return r.ferrite_rx_max_C != null ? +r.ferrite_rx_max_C : null;
      case 'aluminum': return full ? mx(r.aluminum_tx_max_C, r.aluminum_rx_max_C) : (r.aluminum_max_C != null ? +r.aluminum_max_C : null);
      case 'aluminum_tx': return r.aluminum_tx_max_C != null ? +r.aluminum_tx_max_C : (r.aluminum_max_C != null ? +r.aluminum_max_C : null);
      case 'aluminum_rx': return r.aluminum_rx_max_C != null ? +r.aluminum_rx_max_C : null;
      case 'hottest': return r.hottest_C != null ? +r.hottest_C : null;
      default: return null;
    }
  }

  function calPoints(cal) {
    var c = cal;
    return (c && Array.isArray(c.points))
      ? c.points.filter(function (p) { return p && p.part && isFinite(+p.measured_C); })
      : [];
  }

  function calStatus(points, opts) {
    points = Array.isArray(points) ? points : [];
    opts = opts || {};
    if (!points.length) return { tone: 'warn', text: '未导入样机温度点 · 热签核 NOT_VERIFIED' };
    if (!opts.hasIcepak) return { tone: 'warn', text: '已导入 ' + points.length + ' 点，但尚无 Icepak 结果可对比 · 热签核 NOT_VERIFIED' };
    var missing = [];
    if (opts.contactRSource !== 'measured') missing.push('接触热阻未实测');
    if (!opts.htcCalibrated) missing.push('HTC 未标定');
    if (!opts.kCurveProvided) missing.push('k(T)/cp(T) 未提供');
    if (!opts.meshIndependent) missing.push('网格无关性未完成');
    if (points.length < 3) missing.push('样机温度点少于 3 个');
    var maxDev = absMaxDev(opts);
    if (maxDev == null) missing.push('缺少可对比的 Icepak 预测点');
    else if (maxDev > 5) missing.push('最大偏差 ' + maxDev.toFixed(1) + ' K > 5 K');
    if (missing.length) {
      return { tone: 'warn', text: '样机 ' + points.length + ' 点；缺：' + missing.join('、') + ' · 热签核 NOT_VERIFIED' };
    }
    return { tone: 'ok', text: '样机 ' + points.length + ' 点；最大偏差 ' + maxDev.toFixed(1) + ' K；数据完整，热签核 CALIBRATED（工程内部，不等同第三方认证）' };
  }

  function absMaxDev(opts) {
    var v = opts.maxDev;
    return (v == null || !isFinite(+v)) ? null : Math.abs(+v);
  }

  function coreLossPv(FM, f, B_T, T) {
    var s = FM && FM.steinmetz;
    var B = Math.max(B_T || 1e-4, 1e-4);
    var pv;
    if (s && s.k_kW_m3) {
      pv = (+s.k_kW_m3) * Math.pow(f / 1e5, s.alpha || 1.6) * Math.pow(B / 0.2, s.beta || 2.4);
    } else {
      pv = 300 * Math.pow(f / 1e5, 1.6) * Math.pow(B / 0.2, 2.4) * (FM && FM.loss ? FM.loss : 1);
    }
    if (FM && Array.isArray(FM.pv_temp) && FM.pv_temp.length >= 2) {
      var pts = FM.pv_temp.slice().sort(function (a, b) { return a[0] - b[0]; });
      var tt = Math.max(pts[0][0], Math.min(pts[pts.length - 1][0], T == null ? 100 : T));
      var a = pts[0], b = pts[pts.length - 1];
      for (var i = 0; i < pts.length - 1; i++) {
        if (tt >= pts[i][0] && tt <= pts[i + 1][0]) { a = pts[i]; b = pts[i + 1]; break; }
      }
      var fT = b[0] === a[0] ? 1 : (a[1] + (b[1] - a[1]) * (tt - a[0]) / (b[0] - a[0]));
      var f100 = (function () {
        var a2 = pts[0], b2 = pts[pts.length - 1];
        for (var j = 0; j < pts.length - 1; j++) {
          if (100 >= pts[j][0] && 100 <= pts[j + 1][0]) { a2 = pts[j]; b2 = pts[j + 1]; break; }
        }
        return b2[0] === a2[0] ? 1 : (a2[1] + (b2[1] - a2[1]) * (100 - a2[0]) / (b2[0] - a2[0]));
      })();
      if (f100 > 0) pv *= fT / f100;
    }
    return pv;
  }

  global.WPTThermalPayload = {
    build: build, losses: losses, build3d: build3d, solve2d: solve2d,
    predicted: predicted, calPoints: calPoints, calStatus: calStatus,
    coreLossPv: coreLossPv
  };
})(window);
