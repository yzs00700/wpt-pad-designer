"""Offline UI regression. No project, bridge or solver access."""
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright


class CoilTiers(unittest.TestCase):
    def test_coil_targets(self):
        path = Path(__file__).resolve().parents[1] / 'wpt-pad-designer.html'
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.set_default_timeout(5000)
            errors = []
            page.on('pageerror', lambda err: errors.append(str(err)))
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith('file:') else r.abort())
            page.goto(path.as_uri())
            if page.locator('#verdictSec.collapsed').count():
                page.locator('#verdictSec>.rsech').click()
            if page.locator('#endSample').is_visible():
                page.locator('#endSample').click()
            snap = '[state.last.etaCoil,state.last.etaSys,state.last.k,readInputs()]'
            initial = page.evaluate(snap)
            for mode, target, warn in [('economy', 85, 81), ('high', 95, 93.5), ('standard', 90, 85)]:
                page.locator(f'#vcModeSel [data-v={mode}]').click()
                self.assertIn(f'线圈效率目标 ≥ {target}%', page.locator('#vcModeNote').inner_text())
                self.assertEqual(page.evaluate(snap), initial)
                actual = page.evaluate("""([t,w])=>{
                    const d=state.last, a=state.vcRows.find(x=>x.id==='A06');
                    const c=d.checks.find(x=>x.n==='线圈效率预筛');
                    const pair=computePair(readInputs());
                    const check=etaCoil=>coilEfficiencyStatus({...d,systemFeasible:true,etaSys:99,etaCoil});
                    return [a.limit,c.lim,a.status===c.status,c.status===coilEfficiencyStatus(pair),
                            [t,t-0.001,w,w-0.001,null,101].map(check),
                            coilEfficiencyStatus({...d,side:'rx'}),
                            coilEfficiencyStatus({...d,systemFeasible:false}),
                            reportHTML(d,null,null,null).includes('线圈效率预筛')];
                }""", [target, warn])
                self.assertEqual(actual, [f'≥{target} %'] * 2 + [True, True,
                    ['PASS', 'WARN', 'WARN', 'FAIL', 'NOT_VERIFIED', 'NOT_VERIFIED'],
                    'NOT_RUN', 'NOT_VERIFIED', True])
            # Isolate the scan cutoff: every other constraint passes. Only 90% is eligible.
            page.evaluate("""()=>{
                let n=0;
                simulatePlan=()=>({side:'both',systemFeasible:true,etaSys:99,
                    etaCoil:n++===0?90:89.9,systemJ:1,bundleOD:2});
            }""")
            page.locator('#vcScan').click()
            page.locator('#vcScanOut [data-scan]').first.wait_for()
            self.assertEqual(page.locator('#vcScanOut [data-scan]').count(), 1)
            self.assertIn('线圈效率 ≥ 90%', page.locator('#vcScanOut').inner_text())
            self.assertEqual(errors, [])
            browser.close()


if __name__ == '__main__':
    unittest.main()
