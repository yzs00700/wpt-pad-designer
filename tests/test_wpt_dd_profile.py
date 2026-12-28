"""Offline tests of the direct DD adaptive convergence evidence."""
from pathlib import Path
import tempfile
import unittest

from tests.test_wpt_terminal_evidence import load_bridge


class DDProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mod = load_bridge(tmp.name)
        self.project = Path(tmp.name) / 'ui3d_dd_123456.aedt'
        self.profile = self.project.with_suffix('.aedtresults')/'ui3d_dd.results'/'DV1_S40_V0.profile'
        self.profile.parent.mkdir(parents=True)

    def write_profile(self, count=6, flag='converged'):
        text = "$begin 'Profile'\n"
        text += ''.join(f"Name='Pass {i}'\n" for i in range(1, count + 1))
        text += f"ProfileFootnote('I(1, 0, \\'Adaptive Passes {flag}\\')', 0)\n"
        text += "ProfileFootnote('I(2, 1, \\'Stop Time\\', \\'time\\', 1, \\'Status\\', \\'Normal Completion\\')', 0)\n"
        self.profile.write_text(text + "$end 'Profile'\n", encoding='utf8')

    def quality(self, n=6, started=0, status='Normal Completion', design='ui3d_dd', setups=('Setup1',)):
        return self.mod._dd_profile_quality(dict(passes=n, status=status, converged=True),
                                            self.project, design, setups, started, 6)

    def test_positive_at_limit(self):
        self.write_profile()
        self.assertIs(self.quality()['converged'], True)
        self.assertEqual(len(self.quality()['profile_sha256']), 64)

    def test_explicit_nonconvergence_overrides_early_stop(self):
        self.write_profile(4, 'did not converge')
        self.assertIs(self.quality(4)['converged'], False)

    def test_missing_or_stale_never_infer_success(self):
        self.assertIsNone(self.quality(2)['converged'])
        self.write_profile(2)
        self.assertIs(self.quality(2)['converged'], True)
        self.assertIsNone(self.quality(2, self.profile.stat().st_mtime_ns + 1)['converged'])

    def test_mismatched_job_or_passes(self):
        self.write_profile()
        for kw in [dict(design='other'), dict(setups=['Setup2']), dict(setups=['Setup1','Setup2']),
                   dict(n=4), dict(n=True), dict(status='Aborted')]:
            with self.subTest(kw=kw):
                self.assertIsNone(self.quality(**kw)['converged'])
        self.project = self.project.with_name('other.aedt')
        self.assertIsNone(self.quality()['converged'])

    def test_ambiguous_or_contradictory_records(self):
        self.write_profile()
        second = self.profile.with_name('DV1_S42_V0.profile')
        self.profile.rename(second)
        self.write_profile()
        self.assertIsNone(self.quality()['converged'])
        second.unlink()
        text = self.profile.read_text(encoding='utf8')
        self.profile.write_text(text.replace("Name='Pass 2'", "ProfileFootnote('Adaptive Passes did not converge')\nName='Pass 2'"), encoding='utf8')
        self.assertIsNone(self.quality()['converged'])

    def test_partial_or_abnormal_records(self):
        self.write_profile()
        text = self.profile.read_text(encoding='utf8')
        for invalid in [text[:-10], text.replace('Normal Completion','Aborted'),
                        text.replace('Pass 3','Pass 2'), text.replace('converged','pending')]:
            self.profile.write_text(invalid, encoding='utf8')
            self.assertIsNone(self.quality()['converged'])

