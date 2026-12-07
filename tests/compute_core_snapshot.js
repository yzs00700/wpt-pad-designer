/* computeCore characterization harness.
 * Run in the page console (or browser evaluate), then POST the result to a
 * local receiver, or copy the returned object:
 *
 *   await WPTCoreSnapshot.capture('http://127.0.0.1:8777/save');
 *
 * The golden fixture is tests/fixtures/wpt_compute_core_golden_20261207.json.
 */
window.WPTCoreSnapshot = {
  capture: async function (saveUrl) {
    const base = readInputs();
    const cases = [];
    const add = (name, over) => cases.push({ name: name, over: over });
    for (const P of [1000, 3000, 6000, 10000]) add('circ_P' + P, { shape: 'circ', P: P });
    for (const gap of [20, 30, 50]) add('circ_gap' + gap, { shape: 'circ', gap: gap });
    for (const k of ['ferOn', 'aluOn', 'timOn', 'insOn']) add('circ_' + k + '_off', { shape: 'circ', [k]: false });
    for (const dims of [[300, 200, 150, 100], [400, 300, 240, 160]]) {
      const L = dims[0], W = dims[1], l = dims[2], w = dims[3];
      for (const gap of [20, 30, 50]) add('rect_' + L + 'x' + W + '_gap' + gap, {
        shape: 'rect', rectLout: L, rectWout: W, rectLin: l, rectWin: w, gap: gap
      });
    }
    for (const dims of [[250, 100], [300, 180]]) {
      const L = dims[0], l = dims[1];
      for (const gap of [20, 30]) add('sq_' + L + '_gap' + gap, {
        shape: 'sq', rectLout: L, rectWout: L, rectLin: l, rectWin: l, gap: gap
      });
    }
    add('circ_cool_active', { shape: 'circ', cool: 'active', fanQ: 85 });
    add('circ_cool_passive', { shape: 'circ', cool: 'passive' });

    const keys = ['shape', 'P', 'gap', 'OD', 'ID', 'geomLout', 'geomWout', 'geomLin', 'geomWin',
      'N', 'coilH', 'L', 'M', 'k', 'Pcu', 'Peddy', 'Pcore', 'Bmax', 'dT', 'coilT', 'aluT',
      'systemFeasible', 'etaCoil', 'hEff'];
    const rows = [];
    for (const c of cases) {
      try {
        const d = computeCore(Object.assign({}, base, c.over));
        const out = { name: c.name, over: c.over };
        for (const k of keys) {
          const v = d[k];
          if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean' || v === null) out[k] = v;
        }
        rows.push(out);
      } catch (e) {
        rows.push({ name: c.name, over: c.over, error: String(e) });
      }
    }
    const payload = { date: '2026-12-07', source: 'computeCore characterization', count: rows.length, rows: rows };
    if (saveUrl) {
      const r = await fetch(saveUrl, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      return { saved: r.status, count: rows.length };
    }
    return payload;
  }
};
