# -*- coding: utf-8 -*-
"""A0 audit tests with purely synthetic in-memory fixtures.

These tests do not read validation_*.json, seed_projects, product code, or any
file outside the source directory.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import audit_calibration as audit


def base_condition(**overrides):
    """A minimal, self-consistent 3D square single-side synthetic input."""
    condition = {
        "shape": "sq",
        "gap": 20.0,
        "freq": 85000.0,
        "N": 12,
        "geomLout": 100.0,
        "geomWout": 100.0,
        "geomLin": 40.0,
        "geomWin": 40.0,
        "tf": 3.0,
        "ta": 3.0,
        "Dfer": 120.0,
        "DferL": 120.0,
        "Dalu": 110.0,
        "DaluL": 110.0,
        "ferShape": "square",
        "ferMode": "mono",
        "ferMu": 3300.0,
        "aluSig": 35500000.0,
        "ferOn": True,
        "aluOn": True,
        "coilH": 3.0,
        "wireD": 1.5,
    }
    condition.update(overrides)
    return condition


def add_em_record(
    records,
    index=0,
    *,
    job_id=None,
    req_hash="req",
    res_hash="res",
    condition=None,
    side="tx",
    structure="sq",
    observed_L=10.0,
    analytic_L=9.5,
    version="fm-1.0",
    category="em_solver",
    source_type="synthetic_3d",
    solver="maxwell_3d",
    quality=None,
    observed_extra=None,
    analytic_extra=None,
):
    """Add one synthetic record through the production normalization helper."""
    job_id = job_id or f"job-{index}"
    hashes = {}
    if req_hash is not None:
        hashes["req"] = req_hash
    if res_hash is not None:
        hashes["res"] = res_hash
    observed = {"L": observed_L, "L2": None, "M": None, "k": None}
    if observed_extra:
        observed.update(observed_extra)
    analytic = {} if analytic_L is None else {"L": analytic_L}
    if analytic_extra:
        analytic.update(analytic_extra)
    formula = [("/formulaVersion", version)] if version is not None else []
    audit.add_record(
        records,
        file="synthetic_fixture.json",
        pointer=f"/{index}",
        label=f"run-{index}",
        source_type=source_type,
        category=category,
        solver=solver,
        structure=structure,
        side_scope=side,
        raw_condition=condition or base_condition(),
        observed=observed,
        observed_raw={metric: None for metric in audit.METRICS},
        analytic=analytic or None,
        analytic_origin="synthetic submission snapshot" if analytic else None,
        job_id=job_id,
        hashes=hashes,
        formula_found=formula,
        quality=quality or {"converged": True},
    )


def run_pipeline(records):
    audit.assign_condition_keys(records)
    meta = {"anomalies": []}
    samples = audit.build_independent_samples(records, meta)
    audit.classify_samples(samples)
    groups, domains, thermal = audit.group_samples(samples)
    return samples, groups, domains, thermal, meta


class AuditCalibrationSyntheticTests(unittest.TestCase):
    def test_unconfirmed_convergence_is_diagnostic_only(self):
        for value in (None, False, 0, 1, "true"):
            with self.subTest(converged=value):
                records = []
                for i in range(20):
                    add_em_record(records, i, condition=base_condition(N=5+i),
                                  quality={"converged": value})
                samples, groups, domains, *_ = run_pipeline(records)
                self.assertIn("unconfirmed_convergence", samples[0]["issues"])
                self.assertEqual(groups[0]["n_qualified"], 0)
                self.assertFalse(domains[0]["meets_threshold"])

    def test_draft_project_is_not_training_data(self):
        for locked in (None, False, True):
            records = []
            add_em_record(records, source_type="seed_projects")
            records[0]["locked"] = locked
            self.assertEqual(run_pipeline(records)[0][0]["fit_eligible"], locked is True)

    def test_version_cannot_be_borrowed_from_other_run(self):
        records = []
        add_em_record(records, 0, version=None)
        add_em_record(records, 1, version="v2", analytic_L=None)
        samples = run_pipeline(records)[0]
        self.assertEqual(len(samples), 1)
        self.assertFalse(samples[0]["fit_eligible"])

    def test_conflicting_versions_and_blank_version(self):
        self.assertEqual(audit.nonempty_formula_version([("/a", None), ("/b", " v1 ")])[0], "v1")
        self.assertIsNone(audit.nonempty_formula_version([("/a", "v1"), ("/b", "v2")])[0])
        records = []
        add_em_record(records, 0, version="v1")
        add_em_record(records, 1, version="v2")
        sample = run_pipeline(records)[0][0]
        self.assertIn("conflicting_evidence", sample["issues"])
        self.assertFalse(sample["fit_eligible"])

    def test_only_self_inductance_qualifies_for_single_side(self):
        records = []
        add_em_record(records, observed_extra={"M": 3.0, "k": 0.3},
                      analytic_extra={"M": 3.5, "k": 0.35})
        self.assertEqual(run_pipeline(records)[0][0]["fit_metrics"], ["L"])

    def test_duplicate_job_is_one_independent_sample(self):
        # Break caught: same job_id + request/response hash counted twice.
        records = []
        for index in range(2):
            add_em_record(
                records,
                index,
                job_id="job-duplicate",
                req_hash="req-duplicate",
                res_hash="res-duplicate",
            )
        samples, groups, _domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["raw_record_count"], 2)
        self.assertEqual(len(samples[0]["provenance"]), 2)
        self.assertEqual(groups[0]["n_independent"], 1)

    def test_same_condition_different_runs_cannot_make_holdout(self):
        # Break caught: 20 reruns of one condition counted as 20 independent
        # samples, or split into train/holdout despite being one condition.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                job_id=f"job-rerun-{index}",
                req_hash=f"req-{index}",
                res_hash=f"res-{index}",
            )
        samples, groups, _domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["raw_record_count"], 20)
        group = groups[0]
        self.assertEqual(group["n_independent"], 1)
        self.assertEqual(group["n_holdout_eligible"], 1)
        self.assertFalse(group["meets_threshold"])
        self.assertEqual(group["need_more_to_20"], 19)

    def test_different_sides_are_not_merged(self):
        # Break caught: side omitted from the physical-condition dedupe key.
        records = []
        add_em_record(records, 0, job_id="job-tx", req_hash="req-tx", res_hash="res-tx", side="tx")
        add_em_record(records, 1, job_id="job-rx", req_hash="req-rx", res_hash="res-rx", side="rx")
        samples, _groups, _domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 2)
        self.assertEqual({sample["side_scope"] for sample in samples}, {"tx", "rx"})
        self.assertEqual([sample["raw_record_count"] for sample in samples], [1, 1])

    def test_different_winding_is_not_merged(self):
        # Break caught: turns omitted from the physical-condition key.
        records = []
        add_em_record(
            records,
            0,
            job_id="job-12t",
            req_hash="req-12t",
            res_hash="res-12t",
            condition=base_condition(N=12),
        )
        add_em_record(
            records,
            1,
            job_id="job-13t",
            req_hash="req-13t",
            res_hash="res-13t",
            condition=base_condition(N=13),
        )
        samples, _groups, _domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 2)
        self.assertEqual(sorted(sample["condition"]["N_tx"] for sample in samples), [12.0, 13.0])

    def test_missing_formula_version_blocks_training_and_holdout(self):
        # Break caught: missing formulaVersion treated as trainable.
        records = []
        add_em_record(records, 0, version=None)
        samples, groups, _domains, _thermal, _meta = run_pipeline(records)
        sample = samples[0]
        self.assertIn("missing_formula_version", sample["issues"])
        self.assertFalse(sample["fit_eligible"])
        self.assertFalse(sample["holdout_eligible"])
        self.assertEqual(groups[0]["n_fit_eligible"], 0)
        self.assertEqual(groups[0]["n_holdout_eligible"], 0)

    def test_versioned_analytic_pair_is_eligible_control(self):
        # Control: the same fixture becomes eligible only with explicit version.
        records = []
        add_em_record(records, 0, version="fm-1.0")
        samples, _groups, _domains, _thermal, _meta = run_pipeline(records)
        sample = samples[0]
        self.assertNotIn("missing_formula_version", sample["issues"])
        self.assertEqual(sample["comparable_metrics"], ["L"])
        self.assertTrue(sample["fit_eligible"])
        self.assertTrue(sample["holdout_eligible"])

    def test_measured_only_is_never_fit_eligible(self):
        # Break caught: measured-only data entering training/calibration.
        records = []
        add_em_record(
            records,
            0,
            category="measured_only",
            source_type="validation_measured",
            solver=None,
            structure="circ",
            side="tx",
            condition=base_condition(shape="circ"),
            observed_L=31.0,
            analytic_L=38.0,
            version="fm-1.0",
        )
        samples, groups, _domains, _thermal, _meta = run_pipeline(records)
        sample = samples[0]
        self.assertIn("measured_only", sample["issues"])
        self.assertFalse(sample["fit_eligible"])
        self.assertFalse(sample["holdout_eligible"])
        self.assertEqual(groups[0]["category"], "measured_only")
        self.assertEqual(groups[0]["n_fit_eligible"], 0)
        self.assertEqual(len(sample["paired_errors"]), 1)
        self.assertAlmostEqual(
            sample["paired_errors"][0]["rel_error_pct"],
            (38.0 - 31.0) / 31.0 * 100.0,
            places=8,
        )

    def test_zero_is_not_missing_and_zero_reference_has_no_relative_error(self):
        # Break caught: numeric zero coerced to missing, or 0 reference divided by.
        self.assertEqual(audit.num(0), 0.0)
        self.assertIsNone(audit.num(None))
        zero_gap = audit.build_condition({"shape": "circ", "gap": 0})
        missing_gap = audit.build_condition({"shape": "circ"})
        self.assertEqual(zero_gap["gap"], 0.0)
        self.assertIsNone(missing_gap["gap"])
        observed = audit.observed_dict({"L": 0, "M": None})
        self.assertEqual(observed["L"], 0.0)
        self.assertIsNone(observed["M"])

        records = []
        add_em_record(records, 0, observed_L=0.0, analytic_L=2.0, version="fm-1.0")
        samples, _groups, _domains, _thermal, _meta = run_pipeline(records)
        sample = samples[0]
        self.assertEqual(sample["comparable_metrics"], ["L"])
        self.assertTrue(sample["fit_eligible"])
        self.assertEqual(len(sample["paired_errors"]), 1)
        error = sample["paired_errors"][0]
        self.assertEqual(error["abs_error"], 2.0)
        self.assertIsNone(error["rel_error_pct"])

    def test_missing_observation_is_not_coerced_to_zero(self):
        # Break caught: absent observed reference treated as a zero target.
        records = []
        add_em_record(records, 0, observed_L=None, analytic_L=2.0, version="fm-1.0")
        samples, _groups, _domains, _thermal, _meta = run_pipeline(records)
        sample = samples[0]
        self.assertEqual(sample["comparable_metrics"], [])
        self.assertEqual(sample["paired_errors"], [])
        self.assertFalse(sample["fit_eligible"])
        self.assertIn("no_comparable_metric", sample["issues"])
        self.assertEqual(sample["analytic_without_reference"], ["L"])

    def test_only_same_version_qualified_samples_count_toward_threshold(self):
        # Reviewer reproduction: 20 independent conditions, only 5 versioned.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                job_id=f"job-versioned-{index}",
                req_hash=str(index),
                res_hash=str(index),
                condition=base_condition(N=5 + index),
                version="v1" if index < 5 else None,
            )
        samples, groups, domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(domains), 1)
        group = groups[0]
        domain = domains[0]
        self.assertFalse(group["meets_threshold"])
        self.assertFalse(domain["meets_threshold"])
        self.assertEqual(group["n_independent"], 20)
        self.assertEqual(group["n_fit_eligible"], 5)
        self.assertEqual(group["n_qualified"], 5)
        self.assertEqual(group["need_more_to_20"], 15)
        self.assertFalse(group["partition_capacity_ready"])
        self.assertFalse(group["actually_partitioned"])
        self.assertEqual(domain["n_qualified"], 5)
        self.assertEqual(domain["need_more_to_20"], 15)
        self.assertFalse(domain["partition_capacity_ready"])
        self.assertFalse(domain["actually_partitioned"])

    def test_cross_version_records_cannot_pool_to_reach_20(self):
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                job_id=f"job-versions-{index}",
                req_hash=f"req-{index}",
                res_hash=f"res-{index}",
                condition=base_condition(N=5 + index),
                version="v1" if index < 10 else "v2",
            )
        _samples, groups, domains, _thermal, _meta = run_pipeline(records)
        group = groups[0]
        domain = domains[0]
        self.assertFalse(group["meets_threshold"])
        self.assertFalse(domain["meets_threshold"])
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertEqual(group["qualified_formula_version"], "v1")
        self.assertEqual(group["need_more_to_20"], 10)
        self.assertEqual(domain["n_qualified"], 10)

    def test_cross_metric_records_cannot_pool_to_reach_20(self):
        records = []
        for index in range(20):
            kwargs = {}
            if index < 10:
                kwargs = {"observed_L": 10.0 + index, "analytic_L": 9.5 + index}
            else:
                kwargs = {
                    "observed_L": None,
                    "analytic_L": None,
                    "observed_extra": {"M": 4.0 + index},
                    "analytic_extra": {"M": 3.5 + index},
                }
            add_em_record(
                records,
                index,
                job_id=f"job-metrics-{index}",
                side="both_linked",
                req_hash=f"req-{index}",
                res_hash=f"res-{index}",
                condition=base_condition(N=5 + index),
                version="v1",
                **kwargs,
            )
        _samples, groups, domains, _thermal, _meta = run_pipeline(records)
        group = groups[0]
        domain = domains[0]
        self.assertFalse(group["meets_threshold"])
        self.assertFalse(domain["meets_threshold"])
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertIn(group["qualified_metric"], ("L", "M"))
        self.assertEqual(group["need_more_to_20"], 10)
        self.assertEqual(domain["n_qualified"], 10)

    def test_cross_domain_records_cannot_pool_to_reach_20(self):
        records = []
        for index in range(20):
            gap = 20.0 if index < 10 else 30.0
            add_em_record(
                records,
                index,
                job_id=f"job-domain-{index}",
                req_hash=f"req-{index}",
                res_hash=f"res-{index}",
                condition=base_condition(N=5 + index, gap=gap),
                version="v1",
            )
        _samples, groups, domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(domains), 2)
        group = groups[0]
        self.assertFalse(group["meets_threshold"])
        self.assertEqual(group["n_independent"], 20)
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertEqual(group["need_more_to_20"], 10)
        for domain in domains:
            self.assertEqual(domain["n_qualified"], 10)
            self.assertEqual(domain["need_more_to_20"], 10)
            self.assertFalse(domain["meets_threshold"])

    def test_capacity_is_distinct_from_actual_partition(self):
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                job_id=f"job-ready-{index}",
                req_hash=f"req-{index}",
                res_hash=f"res-{index}",
                condition=base_condition(N=5 + index),
                version="v1",
            )
        _samples, groups, domains, _thermal, _meta = run_pipeline(records)
        for result in (groups[0], domains[0]):
            self.assertTrue(result["meets_threshold"])
            self.assertTrue(result["partition_capacity_ready"])
            self.assertEqual(result["n_qualified"], 20)
            self.assertGreaterEqual(result["n_holdout_candidates"], 5)
            self.assertEqual(len(set(result["holdout_candidate_ids"])), result["n_holdout_candidates"])
            self.assertTrue(set(result["holdout_candidate_ids"]).issubset(set(result["qualified_sample_ids"])))
            self.assertFalse(result["actually_partitioned"])
            self.assertEqual(result["actual_holdout_sample_ids"], [])
            self.assertEqual(result["actual_train_sample_ids"], [])

    def test_turn_ins_and_bundle_od_normalize_zero_separately_from_missing(self):
        missing = audit.build_condition(base_condition())
        zero = audit.build_condition(base_condition(turnIns=0, bundleOD=0))
        other = audit.build_condition(base_condition(turnIns=0.2, bundleOD=2.4))
        self.assertIsNone(missing["turn_ins"])
        self.assertIsNone(missing["bundle_od"])
        self.assertEqual(zero["turn_ins"], 0.0)
        self.assertEqual(zero["bundle_od"], 0.0)
        self.assertEqual(other["turn_ins"], 0.2)
        self.assertEqual(other["bundle_od"], 2.4)
        self.assertNotEqual(zero, missing)
        self.assertNotEqual(zero, other)
        alias = audit.build_condition(base_condition(turnIns=0, bundleInput=0))
        self.assertEqual(alias["bundle_od"], 0.0)
        explicit = audit.build_condition(base_condition(bundleInput=2.0, bundleOD=9.9))
        self.assertEqual(explicit["bundle_od"], 2.0)

        rx_missing = audit.build_condition(base_condition(rx={"shape": "sq", "OD": 80, "ID": 30}))
        rx_zero = audit.build_condition(
            base_condition(rx={"shape": "sq", "OD": 80, "ID": 30, "turnIns": 0, "bundleOD": 0})
        )
        rx_other = audit.build_condition(
            base_condition(rx={"shape": "sq", "OD": 80, "ID": 30, "turnIns": 0.2, "bundleOD": 2.4})
        )
        rx_alias = audit.build_condition(
            base_condition(rx={"shape": "sq", "OD": 80, "ID": 30, "turnIns": 0, "bundleInput": 0})
        )
        self.assertIsNone(rx_missing["rx"].get("turn_ins"))
        self.assertIsNone(rx_missing["rx"].get("bundle_od"))
        self.assertEqual(rx_zero["rx"]["turn_ins"], 0.0)
        self.assertEqual(rx_zero["rx"]["bundle_od"], 0.0)
        self.assertEqual(rx_other["rx"]["turn_ins"], 0.2)
        self.assertEqual(rx_other["rx"]["bundle_od"], 2.4)
        self.assertEqual(rx_alias["rx"]["bundle_od"], 0.0)
        self.assertNotEqual(rx_zero, rx_missing)
        self.assertNotEqual(rx_zero, rx_other)

    def test_dedupe_keeps_tx_and_rx_turn_ins_and_bundle_od_distinct(self):
        rx_a = {"shape": "sq", "OD": 80, "ID": 30, "N": 8, "turnIns": 0, "bundleOD": 1.2}
        rx_b_turn = {**rx_a, "turnIns": 0.2}
        rx_b_bundle = {**rx_a, "bundleOD": 1.6}
        cases = [
            ("tx-turn-ins", "tx", base_condition(turnIns=0), base_condition(turnIns=0.2)),
            ("tx-bundle-od", "tx", base_condition(bundleOD=1.2), base_condition(bundleOD=1.6)),
            ("rx-turn-ins", "both_split", base_condition(rx=rx_a), base_condition(rx=rx_b_turn)),
            ("rx-bundle-od", "both_split", base_condition(rx=rx_a), base_condition(rx=rx_b_bundle)),
        ]
        for solver in ("maxwell_3d", "maxwell_2d"):
            for label, side, cond_a, cond_b in cases:
                with self.subTest(solver=solver, case=label):
                    records = []
                    add_em_record(
                        records, 0,
                        job_id=f"a-{solver}-{label}",
                        req_hash=f"req-a-{solver}-{label}",
                        res_hash=f"res-a-{solver}-{label}",
                        side=side,
                        solver=solver,
                        condition=cond_a,
                    )
                    add_em_record(
                        records, 1,
                        job_id=f"b-{solver}-{label}",
                        req_hash=f"req-b-{solver}-{label}",
                        res_hash=f"res-b-{solver}-{label}",
                        side=side,
                        solver=solver,
                        condition=cond_b,
                    )
                    samples, _groups, _domains, _thermal, _meta = run_pipeline(records)
                    self.assertEqual(len(samples), 2)


if __name__ == "__main__":
    unittest.main()
