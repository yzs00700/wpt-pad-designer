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
    return {
      OD: d.OD, ID: d.ID, shape: d.shape,
      geomLout: d.geomLout || 0, geomWout: d.geomWout || 0,
      geomLin: d.geomLin || 0, geomWin: d.geomWin || 0,
      gap: d.gap, Dfer: d.Dfer, DferL: d.DferL, Dalu: d.Dalu, DaluL: d.DaluL,
      timD: d.timD, timL: d.timL, tf: d.tf, ta: d.ta,
      tim: d.tim, timK: d.timK, ins: d.ins, coilH: d.coilH,
      ferShape: d.ferShape, ferR: d.ferR,
      aluType: d.aluType, finH: d.finH, finW: d.finW, finPitch: d.finP,
      areaFactor: d.finFactor, baseHtc: 10,
      insOn: !!d.insOn, timOn: !!d.timOn, ferOn: !!d.ferOn, aluOn: !!d.aluOn,
      cool: d.cool, fan: d.fan, fanQ: d.fanQ, hEff: d.hEff, htcCalibrated: false,
      loss_coil: L.coil, loss_coil_rx: L.coilRx, loss_alu: L.alu, loss_fer: L.fer,
      loss_src: L.src,
      meshType: opts.meshType,
      fullModel: fullModel ? 1 : 0,
      contactR: contactR,
      contactRSource: opts.contactRSource || 'equiv',
      radiation: radiation ? 1 : 0,
      ambient: d.amb,
      label: 'live_' + String(src).toLowerCase()
    };
  }

  global.WPTThermalPayload = { build: build };
})(window);
