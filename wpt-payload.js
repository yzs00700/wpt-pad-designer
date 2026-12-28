/* WPT Pad Designer thermal payload builder.
 * Source file: build_payload.py inlines this into wpt-pad-designer.html.
 * Keep this function pure: no DOM access, no global state.
 */
(function (global) {
  'use strict';

  function thermalSide(d) {
    return {
      OD: d.OD, ID: d.ID, shape: d.shape,
      structureType: d.structureType, coilShape: d.coilShape,
      arrayLayout: d.arrayLayout, arrayCount: d.arrayCount, arrayPitch: d.arrayPitch,
      arrayOverlap: d.arrayOverlap, arrayPlaneGap: d.arrayPlaneGap, arrayActiveTx: d.arrayActiveTx,
      geomLout: d.geomLout || 0, geomWout: d.geomWout || 0,
      geomLin: d.geomLin || 0, geomWin: d.geomWin || 0,
      Dfer: d.Dfer, DferL: d.DferL, Dalu: d.Dalu, DaluL: d.DaluL,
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
      areaFactor: d.finFactor,
      hEff: d.hEff, insOn: !!d.insOn, timOn: !!d.timOn, ferOn: !!d.ferOn, aluOn: !!d.aluOn,
    };
  }

  function build(d, L, opts) {
    d = d || {};
    L = L || {};
    opts = opts || {};
    var src = opts.src || '3D';
    var fullModel = !!opts.fullModel;
    var split = d.rxLinked === false;
    if (split && !d.rx) throw new Error('缺少 RX 独立几何');
    if (!fullModel && split && d.side !== 'tx' && d.side !== 'rx')
      throw new Error('分侧半模型请先选择仅 TX 或仅 RX，或改用全模型');
    var useRx = !fullModel && d.side === 'rx';
    for (const key of (fullModel ? ['coil','fer','alu','coilRx','ferRx','aluRx'] :
          (useRx ? ['coilRx','ferRx','aluRx'] : ['coil','fer','alu']))) {
      if (L[key] === null) throw new Error('缺少有效热源 '+key+'，无法进行温度筛查');
    }
    var radiation = !!opts.radiation;
    var contactR = (opts.contactR == null) ? 0 : +opts.contactR;
    if (!isFinite(contactR)) contactR = 0;
    var baseHtc = (opts.baseHtc == null) ? 10 : +opts.baseHtc;
    if (!isFinite(baseHtc) || baseHtc <= 0) baseHtc = 10;
    return {
      ...thermalSide(useRx && split ? d.rx : d),
      rx: fullModel && split ? thermalSide(d.rx) : null,
      modelSide: fullModel ? 'both' : (useRx ? 'rx' : 'tx'),
      gap: d.gap, baseHtc: baseHtc,
      cool: d.cool, fan: d.fan, fanQ: d.fanQ, htcCalibrated: !!opts.htcCalibrated,
      loss_coil: useRx ? L.coilRx : L.coil, loss_coil_rx: L.coilRx,
      loss_alu: useRx ? L.aluRx : L.alu, loss_fer: useRx ? L.ferRx : L.fer,
      loss_alu_rx: L.aluRx, loss_fer_rx: L.ferRx,
      loss_src: useRx ? {...L.src, coil:L.src?.coilRx, alu:L.src?.aluRx, fer:L.src?.ferRx} : L.src,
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

  // 旧存档的 RMS 标签不足以证明 AEDT 实际收到了正弦峰值。禁止自动升级旧损耗。
  function validExcitation(f) {
    const e = f?.excitation;
    if (e?.basis !== 'rms_to_peak_v1') return false;
    return ['tx','rx'].every(side => {
      const rms = e['I_'+side+'_rms'], peak = e['I_'+side+'_peak'];
      return Number.isFinite(rms) && rms > 0 && Number.isFinite(peak) && peak > 0 &&
        Math.abs(peak - Math.SQRT2 * rms) <= 1e-8 * peak && Number.isFinite(e['phase_'+side+'_deg']);
    });
  }

  function losses(d, opts) {
    d = d || {};
    opts = opts || {};
    // 3D 为矩阵激励。2D 必须明确给出双线圈工作损耗，缺证据时只使用分侧解析筛查值。
    var f = opts.fem?.loss_operating_valid === true && validExcitation(opts.fem) ? opts.fem : null;
    var split = d.rxLinked === false, rx = split ? d.rx : (d.rx || d);
    if (!rx) throw new Error('缺少 RX 独立几何');
    var result = {src:{}};
    const valid = v => Number.isFinite(v) && v >= 0;
    function use(key, watts, label) {
      result[key] = valid(watts) ? watts : null;
      result.src[key] = valid(watts) ? label : '缺少有效损耗';
    }
    // 2D 的 alu_loss_total / core_loss_total_range_W 是双侧合计（W）；同几何两侧电流不同，
    // 不能把总量对半分给 TX/RX 热源。只有明确带侧别的分侧值（含真实 0）才优先；
    // 否则退回该侧自身的解析筛查值（标注侧别）；解析值也不可用时显式缺失（null），不得写 0。
    function side(sd, id, suffix) {
      const copper = f?.['stranded_loss_'+id], alu = f?.['alu_loss_'+id];
      const label = id.toUpperCase();
      if (valid(copper)) use('coil'+suffix, copper, '2D Litz '+label);
      else use('coil'+suffix, sd.Pcu, label+' 解析 Pcu');
      if (sd.aluOn === false) use('alu'+suffix, 0, '未安装');
      else if (valid(alu)) use('alu'+suffix, alu, '2D '+label+' 铝损');
      else use('alu'+suffix, sd.Peddy, label+' 解析 Peddy');
      if (sd.ferOn === false) use('fer'+suffix, 0, '未安装');
      else use('fer'+suffix, sd.Pcore, label+' 解析 Pcore'); // computeCore 的 Pcore 已按单板计算
    }
    side(d, 'tx', ''); side(rx, 'rx', 'Rx');
    return result;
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
      turnIns: d.turnIns, copperEqD: d.copperEqD, bundleOD: d.bundleOD, lead_mm: d.leadLen, leadExit: d.leadExit,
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
      geomLout: rx.geomLout, geomWout: rx.geomWout, geomLin: rx.geomLin, geomWin: rx.geomWin,
      ferOn: rx.ferOn, aluOn: rx.aluOn, timOn: rx.timOn, insOn: rx.insOn,
      shape: rx.shape, OD: rx.OD, ID: rx.ID, N: rx.N, tf: rx.tf, ta: rx.ta,
      Dfer: rx.Dfer, DferL: rx.DferL, Dalu: rx.Dalu, DaluL: rx.DaluL,
      timD: rx.timD, timL: rx.timL, aluType: rx.aluType,
      ferShape: rx.ferShape, ferMode: rx.ferMode, ferR: rx.ferR,
      tile: rx.tile, gapTile: rx.gapTile, coilH: rx.coilH, aluSig: rx.aluSig,
      ins: Math.max(0.01, rx.ins), tim: Math.max(0.01, rx.tim),
      ferMu: rx.mu0, ferName: rx.ferName,
      turnIns: rx.turnIns, copperEqD: rx.copperEqD, bundleOD: rx.bundleOD, lead_mm: rx.leadLen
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
      bundleOD: rx.bundleOD, ferOn: rx.ferOn, aluOn: rx.aluOn, insOn: rx.insOn, timOn: rx.timOn,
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
      bundleOD: d.bundleOD, ferOn: d.ferOn, aluOn: d.aluOn, insOn: d.insOn, timOn: d.timOn,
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
    const read = key => Number.isFinite(r[key]) ? r[key] : null;
    if (part === 'hottest') return read('hottest_C');
    const match = /^(coil|ferrite|aluminum)(?:_(tx|rx))?$/.exec(part);
    if (!match) return null;
    const [, material, side] = match;
    const keys = {
      coil: {tx:'coil_tx_max_C', rx:'coil_rx_max_C'},
      ferrite: {tx:'ferrite_tx_max_C', rx:'ferrite_rx_max_C'},
      aluminum: {tx:'aluminum_tx_max_C', rx:'aluminum_rx_max_C'}
    };
    const peak = key => read(keys[material][key]);
    if (r.full_model === true) {
      // A missing side cannot inherit the other side's or the global peak.
      if (side) return peak(side);
      const both = [peak('tx'), peak('rx')].filter(Number.isFinite);
      return both.length ? Math.max(...both) : null;
    }
    if (!side) return read(material + '_max_C');
    if (r.model_side && r.model_side !== side) return null;
    const value = peak(side);
    return value == null && r.full_model === false && r.model_side === side
      ? read(material + '_max_C') : value;
  }

  function measuredC(value) {
    if (typeof value === 'string' && /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(value.trim())) value = Number(value);
    return Number.isFinite(value) && value > -50 && value < 400 ? value : null;
  }

  function calPoints(cal) {
    return cal && Array.isArray(cal.points)
      ? cal.points.filter(p => p && /^(?:(?:coil|ferrite|aluminum)(?:_(?:tx|rx))?|hottest)$/.test(p.part) &&
          typeof p.part === 'string' && measuredC(p.measured_C) !== null) : [];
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
    if (new Set(points.map(p => p.part)).size < 3) missing.push('样机温度点少于 3 个不同部位');
    if (opts.matchedCount !== points.length) missing.push('部分温度点缺同侧预测值');
    var maxDev = absMaxDev(opts);
    if (maxDev == null) missing.push('缺少可对比的 Icepak 预测点');
    else if (maxDev > 5) missing.push('最大偏差 ' + maxDev.toFixed(1) + ' K > 5 K');
    if (missing.length) {
      return { tone: 'warn', text: '样机 ' + points.length + ' 点；缺：' + missing.join('、') + ' · 热签核 NOT_VERIFIED' };
    }
    return { tone: 'warn', text: '样机 ' + points.length + ' 点；最大偏差 ' + maxDev.toFixed(1) + ' K；温度点对照完成 · 热签核 NOT_VERIFIED' };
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
    build: build, losses: losses, validExcitation: validExcitation, build3d: build3d, solve2d: solve2d,
    predicted: predicted, measuredC: measuredC, calPoints: calPoints, calStatus: calStatus,
    coreLossPv: coreLossPv
  };
})(window);
