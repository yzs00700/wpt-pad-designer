"""Synthetic domain, pairing and error-report checks. No project I/O."""
import json
import unittest

if __package__:
    from .test_audit_calibration import add_em_record, audit, base_condition, run_pipeline
else:
    from test_audit_calibration import add_em_record, audit, base_condition, run_pipeline


class DomainDiagnostics(unittest.TestCase):
    def test_zero_reference_is_in_mae_not_mape_and_raw_is_not_counted_twice(self):
        records = []
        add_em_record(records, 0, observed_L=10, analytic_L=7)
        records[0]["observed_raw"]["L"] = 11
        add_em_record(records, 1, condition=base_condition(N=13), observed_L=0, analytic_L=1)
        samples, groups, domains, _, _ = run_pipeline(records)
        errors = [e for s in samples for e in s["paired_errors"]]
        self.assertCountEqual([(e["signed_error"], e["abs_error"]) for e in errors],
                              [(-3, 3), (-4, 4), (1, 1)])
        row, = domains[0]["metric_diagnostics"]
        self.assertEqual((row["n_paired"], row["n_relative"]), (2, 1))
        self.assertEqual((row["mae"], row["bias"], row["mape_pct"]), (2, -1, 30))
        self.assertIn("MAE=2", groups[0]["primary_error_summary"])
        self.assertEqual((row["need_more_to_20"], row["need_more_holdout_to_5"]), (18, 3))
        self.assertIsNone(row["calibrated_holdout_error"])

    def test_unpaired_duplicate_cannot_fill_in_an_analytic(self):
        records = []
        add_em_record(records, 0, analytic_L=None, observed_extra={"M": 2}, side="both_linked")
        add_em_record(records, 1, analytic_L=8, side="both_linked")
        samples, groups, domains, _, _ = run_pipeline(records)
        self.assertEqual(len(samples), 1)
        self.assertFalse(samples[0]["paired_errors"])
        self.assertIsNone(groups[0]["primary_error_summary"])
        for row in domains[0]["metric_diagnostics"]:
            self.assertEqual(row["n_paired"], 0)
            for key in ("mae", "bias", "mape_pct"):
                self.assertIsNone(row[key])

    def test_versions_metrics_and_missing_versions_are_separate(self):
        records = []
        for i, version in enumerate(("a", "b", None)):
            add_em_record(records, i, version=version, side="both_split",
                          condition=base_condition(N=12+i), analytic_L=9-i,
                          observed_extra={"k": 0}, analytic_extra={"k": 0})
        _, _, domains, _, _ = run_pipeline(records)
        rows = {(r["formula_version"], r["metric"]): r for r in domains[0]["metric_diagnostics"]}
        self.assertEqual(len(rows), 12)
        for i, version in enumerate(("a", "b", None)):
            self.assertEqual(rows[version, "L"]["bias"], -1-i)
            self.assertEqual(rows[version, "L"]["n_qualified"], int(version is not None))
            self.assertEqual(rows[version, "k"]["mae"], 0)
            self.assertIsNone(rows[version, "k"]["mape_pct"])
            self.assertIsNone(rows[version, "M"]["mae"])

    def test_material_and_gap_keys_do_not_round_or_ignore_rx(self):
        for solver in ("maxwell_2d", "maxwell_3d"):
            for change in ({"gap": 20.000001}, {"aluSig": 35500001}, {"aluMat": "Al"},
                           {"rx": {"ferMat": "A"}}, {"rx": {"aluSig": 0}},
                           {"rx": {"ferMu": 3300}}, {"rx": {"aluMat": "Al"}}):
                with self.subTest(solver=solver, change=change):
                    records = []
                    for i, fields in enumerate(({}, change)):
                        add_em_record(records, i, solver=solver, side="both_split",
                                      condition=base_condition(OD=100, **fields))
                    samples, groups, domains, _, _ = run_pipeline(records)
                    self.assertEqual((len(samples), len(domains)), (2, 2))
                    self.assertEqual(groups[0]["n_qualified"], 1)

    def test_measured_and_thermal_have_no_training_deficit(self):
        records = []
        add_em_record(records, 0, category="measured_only", observed_extra={"M": 2}, analytic_extra={"M": 3})
        add_em_record(records, 1, category="thermal")
        samples, groups, domains, thermal, _ = run_pipeline(records)
        domain, = domains
        row, = domain["metric_diagnostics"]
        self.assertEqual((row["metric"], row["n_paired"], row["n_qualified"]), ("L", 1, 0))
        self.assertEqual(sum(len(s["paired_errors"]) for s in samples), 1)
        self.assertIsNone(row["need_more_to_20"])
        self.assertIsNone(row["need_more_holdout_to_5"])
        self.assertNotIn("metric_diagnostics", thermal[0])
        self.assertNotIn("None", audit.build_missing_plan(groups)[0]["action"])

    def test_zero_baseline_drift_produces_valid_json_not_infinity(self):
        records = []
        add_em_record(records, 0, observed_L=0)
        add_em_record(records, 1, observed_L=5)
        result = run_pipeline(records)
        self.assertFalse(result[0][0]["fit_eligible"])
        json.dumps(result, allow_nan=False)
