# -*- coding: utf-8 -*-
"""Isolation and qualification-flow tests for audit_calibration.py.

Only in-memory synthetic fixtures are used.  The test never reads validation_*.json,
seed_projects, user projects, services, solvers, or files outside the audit copy.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
AUDIT_DIR = HERE.parent
if str(AUDIT_DIR) not in sys.path:
    sys.path.insert(0, str(AUDIT_DIR))

import audit_calibration as audit  # noqa: E402

_DEFAULT = object()


def base_condition(**overrides):
    """A minimal, self-consistent 3D square single-side synthetic condition."""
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
    condition=None,
    job_id=None,
    run_id=None,
    req_hash=None,
    res_hash=None,
    side="tx",
    structure=None,
    observed_L=10.0,
    analytic_L=9.5,
    observed_extra=None,
    analytic_extra=None,
    version="v1",
    category="em_solver",
    source_type="validation_3d",
    solver=_DEFAULT,
    quality=_DEFAULT,
    locked=True,
):
    """Add one synthetic record through the production normalization helper."""
    condition = condition if condition is not None else base_condition(N=5 + index)
    if structure is None:
        structure = "circ" if condition.get("shape") == "circ" else "sq"
    if solver is _DEFAULT:
        solver = None if category == "measured_only" else "maxwell_3d"
    if quality is _DEFAULT:
        quality = {"converged": True}
    observed = {"L": observed_L, "L2": None, "M": None, "k": None}
    if observed_extra:
        observed.update(observed_extra)
    analytic = {} if analytic_L is None else {"L": analytic_L}
    if analytic_extra:
        analytic.update(analytic_extra)
    formula = [("/formulaVersion", version)] if version is not None else []
    audit.add_record(
        records,
        file="synthetic_isolation_fixture.json",
        pointer=f"/synthetic/{index}",
        label=f"run-{index}",
        source_type=source_type,
        category=category,
        solver=solver,
        structure=structure,
        side_scope=side,
        raw_condition=condition,
        observed=observed,
        observed_raw={metric: None for metric in audit.METRICS},
        analytic=analytic or None,
        analytic_origin="synthetic isolation fixture" if analytic else None,
        job_id=job_id if job_id is not None else f"job-{index}",
        hashes={
            "req": req_hash if req_hash is not None else f"req-{index}",
            "res": res_hash if res_hash is not None else f"res-{index}",
        },
        formula_found=formula,
        quality=quality,
        run_id=run_id if run_id is not None else f"run-{index}",
        locked=locked,
    )


def run_pipeline(records):
    audit.assign_condition_keys(records)
    meta = {"anomalies": []}
    samples = audit.build_independent_samples(records, meta)
    audit.classify_samples(samples)
    groups, domains, thermal = audit.group_samples(samples)
    return samples, groups, domains, thermal, meta


def records_with_distinct_conditions(count, *, condition_overrides=None, **record_kwargs):
    records = []
    overrides = condition_overrides or {}
    for index in range(count):
        extra = overrides(index) if callable(overrides) else dict(overrides)
        add_em_record(
            records,
            index,
            condition=base_condition(N=5 + index, **extra),
            **record_kwargs,
        )
    return records


class AuditIsolationTests(unittest.TestCase):
    def test_same_condition_and_changed_run_ids_count_as_one_sample(self):
        # Same physical condition re-solved with new job, hashes and run_id:
        # still one independent condition and one raw-record cluster.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                condition=base_condition(N=17, turnIns=0),
                job_id=f"job-rerun-{index}",
                run_id=f"run-rerun-{index}",
                req_hash=f"req-rerun-{index}",
                res_hash=f"res-rerun-{index}",
            )
        samples, groups, domains, thermal, meta = run_pipeline(records)
        self.assertEqual(len(samples), 1)
        sample = samples[0]
        self.assertEqual(sample["raw_record_count"], 20)
        self.assertEqual(len(sample["provenance"]), 20)
        self.assertEqual(len({item["run_id"] for item in sample["provenance"]}), 20)
        self.assertEqual(sample["fit_metrics"], ["L"])
        self.assertEqual(sample["issues"], [])
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["n_independent"], 1)
        self.assertEqual(groups[0]["n_fit_eligible"], 1)
        self.assertEqual(groups[0]["n_qualified"], 1)
        self.assertEqual(groups[0]["n_holdout_candidates"], 1)
        self.assertFalse(groups[0]["meets_threshold"])
        self.assertFalse(groups[0]["partition_capacity_ready"])
        self.assertEqual(groups[0]["need_more_to_20"], 19)
        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0]["n_qualified"], 1)
        self.assertFalse(domains[0]["meets_threshold"])
        self.assertEqual(domains[0]["need_more_to_20"], 19)
        self.assertEqual(thermal, [])
        self.assertEqual(meta["anomalies"], [])

        # Same job/hash identity but different run IDs still collapses to one sample.
        records = []
        add_em_record(
            records, 0, job_id="job-same", run_id="run-a",
            req_hash="req-same", res_hash="res-same",
            condition=base_condition(N=18),
        )
        add_em_record(
            records, 1, job_id="job-same", run_id="run-b",
            req_hash="req-same", res_hash="res-same",
            condition=base_condition(N=18),
        )
        samples, groups, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["raw_record_count"], 2)
        self.assertEqual(
            {item["run_id"] for item in samples[0]["provenance"]},
            {"run-a", "run-b"},
        )
        self.assertEqual(groups[0]["n_independent"], 1)
        self.assertEqual(groups[0]["n_qualified"], 1)

        # Re-solving the same condition with a different observed result is a
        # value conflict, not a second qualified sample or a usable single sample.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                condition=base_condition(N=19, turnIns=0),
                observed_L=10.0 + (0.5 if index % 2 else 0.0),
                job_id=f"job-drift-{index}",
                run_id=f"run-drift-{index}",
                req_hash=f"req-drift-{index}",
                res_hash=f"res-drift-{index}",
            )
        samples, groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["raw_record_count"], 20)
        self.assertTrue(samples[0]["duplicate_discrepancies"])
        self.assertIn("conflicting_evidence", samples[0]["issues"])
        self.assertEqual(samples[0]["fit_metrics"], [])
        self.assertFalse(samples[0]["fit_eligible"])
        self.assertFalse(samples[0]["holdout_eligible"])
        self.assertFalse(groups[0]["meets_threshold"])
        self.assertEqual(groups[0]["n_qualified"], 0)
        self.assertEqual(groups[0]["need_more_to_20"], 20)
        self.assertEqual(domains[0]["n_qualified"], 0)

    def test_19_versus_20_threshold_and_capacity_is_not_actual_partition(self):
        records = records_with_distinct_conditions(19, locked=True)
        samples, groups, domains, thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 19)
        self.assertTrue(all(s["fit_eligible"] for s in samples))
        self.assertTrue(all(s["fit_metrics"] == ["L"] for s in samples))
        self.assertEqual(len(groups), 1)
        group19 = groups[0]
        self.assertEqual(group19["n_independent"], 19)
        self.assertEqual(group19["n_fit_eligible"], 19)
        self.assertEqual(group19["n_holdout_eligible"], 19)
        self.assertEqual(group19["n_qualified"], 19)
        self.assertEqual(group19["n_holdout_candidates"], 19)
        self.assertEqual(group19["qualified_metric"], "L")
        self.assertEqual(group19["qualified_formula_version"], "v1")
        self.assertFalse(group19["meets_threshold"])
        self.assertFalse(group19["partition_capacity_ready"])
        self.assertEqual(group19["need_more_to_20"], 1)
        self.assertEqual(group19["need_more_holdout_to_5"], 0)
        self.assertFalse(group19["actually_partitioned"])
        for field in (
            "actual_holdout_sample_ids", "actual_train_sample_ids",
            "holdout_sample_ids", "train_sample_ids",
        ):
            self.assertEqual(group19[field], [])
        self.assertEqual(len(set(group19["qualified_sample_ids"])), 19)
        self.assertEqual(len(set(group19["holdout_candidate_ids"])), 19)
        self.assertTrue(
            set(group19["holdout_candidate_ids"]).issubset(
                set(group19["qualified_sample_ids"])
            )
        )
        self.assertEqual(len(domains), 1)
        domain19 = domains[0]
        self.assertEqual(domain19["n_qualified"], 19)
        self.assertEqual(domain19["n_holdout_candidates"], 19)
        self.assertFalse(domain19["meets_threshold"])
        self.assertFalse(domain19["partition_capacity_ready"])
        self.assertEqual(domain19["need_more_to_20"], 1)
        self.assertEqual(domain19["need_more_holdout_to_5"], 0)
        self.assertFalse(domain19["actually_partitioned"])
        self.assertEqual(domain19["actual_holdout_sample_ids"], [])
        self.assertEqual(domain19["actual_train_sample_ids"], [])
        self.assertEqual(thermal, [])

        records = records_with_distinct_conditions(20, locked=True)
        samples, groups, domains, thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertTrue(all(s["fit_eligible"] for s in samples))
        self.assertEqual(len(groups), 1)
        group20 = groups[0]
        self.assertEqual(group20["n_independent"], 20)
        self.assertEqual(group20["n_fit_eligible"], 20)
        self.assertEqual(group20["n_holdout_eligible"], 20)
        self.assertEqual(group20["n_qualified"], 20)
        self.assertEqual(group20["n_holdout_candidates"], 20)
        self.assertEqual(group20["qualified_metric"], "L")
        self.assertEqual(group20["qualified_formula_version"], "v1")
        self.assertTrue(group20["meets_threshold"])
        self.assertTrue(group20["partition_capacity_ready"])
        self.assertEqual(group20["need_more_to_20"], 0)
        self.assertEqual(group20["need_more_holdout_to_5"], 0)
        self.assertGreaterEqual(group20["n_holdout_candidates"], 5)
        self.assertEqual(
            set(group20["qualified_sample_ids"]),
            {sample["sample_id"] for sample in samples},
        )
        self.assertEqual(len(set(group20["qualified_sample_ids"])), 20)
        self.assertEqual(
            len(set(group20["holdout_candidate_ids"])),
            len(group20["holdout_candidate_ids"]),
        )
        self.assertGreaterEqual(len(group20["holdout_candidate_ids"]), 5)
        self.assertTrue(
            set(group20["holdout_candidate_ids"]).issubset(
                set(group20["qualified_sample_ids"])
            )
        )
        # Capacity is only readiness; this pipeline must never fabricate a split.
        self.assertFalse(group20["actually_partitioned"])
        for field in (
            "actual_holdout_sample_ids", "actual_train_sample_ids",
            "holdout_sample_ids", "train_sample_ids",
        ):
            self.assertEqual(group20[field], [])
        self.assertEqual(len(domains), 1)
        domain20 = domains[0]
        self.assertEqual(domain20["n_qualified"], 20)
        self.assertEqual(domain20["n_holdout_candidates"], 20)
        self.assertTrue(domain20["meets_threshold"])
        self.assertTrue(domain20["partition_capacity_ready"])
        self.assertEqual(domain20["need_more_to_20"], 0)
        self.assertEqual(domain20["need_more_holdout_to_5"], 0)
        self.assertFalse(domain20["actually_partitioned"])
        for field in (
            "actual_holdout_sample_ids", "actual_train_sample_ids",
            "holdout_sample_ids", "train_sample_ids",
        ):
            self.assertEqual(domain20[field], [])
        self.assertEqual(thermal, [])

    def test_cross_version_metric_gap_and_named_material_cannot_pool_to_20(self):
        # 10 v1 + 10 v2 under the same domain: neither version reaches 20.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                condition=base_condition(N=5 + index),
                version="v1" if index < 10 else "v2",
            )
        samples, groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertFalse(group["meets_threshold"])
        self.assertFalse(group["partition_capacity_ready"])
        self.assertEqual(group["need_more_to_20"], 10)
        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0]["n_qualified"], 10)
        self.assertFalse(domains[0]["meets_threshold"])
        by_id = {sample["sample_id"]: sample for sample in samples}
        self.assertEqual(len(group["qualified_sample_ids"]), 10)
        self.assertTrue(all(
            by_id[sample_id]["formula_version"] == group["qualified_formula_version"]
            for sample_id in group["qualified_sample_ids"]
        ))

        # 10 L-only + 10 M-only on a two-sided linked condition: best metric is 10.
        records = []
        for index in range(20):
            kwargs = {}
            if index >= 10:
                kwargs = {
                    "observed_L": None,
                    "analytic_L": None,
                    "observed_extra": {"M": 4.0 + index},
                    "analytic_extra": {"M": 3.5 + index},
                }
            add_em_record(
                records,
                index,
                condition=base_condition(N=5 + index),
                side="both_linked",
                **kwargs,
            )
        samples, groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertTrue(all(s["fit_eligible"] for s in samples))
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertFalse(group["meets_threshold"])
        self.assertFalse(group["partition_capacity_ready"])
        self.assertEqual(group["need_more_to_20"], 10)
        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0]["n_qualified"], 10)
        self.assertFalse(domains[0]["meets_threshold"])
        by_id = {sample["sample_id"]: sample for sample in samples}
        self.assertIn(group["qualified_metric"], ("L", "M"))
        self.assertEqual(len(group["qualified_sample_ids"]), 10)
        self.assertTrue(all(
            group["qualified_metric"] in by_id[sample_id]["fit_metrics"]
            for sample_id in group["qualified_sample_ids"]
        ))

        # 10 gap=20 + 10 gap=30: two domains of 10, group maximum is 10.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                condition=base_condition(N=5 + index, gap=20.0 if index < 10 else 30.0),
            )
        samples, groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertFalse(group["meets_threshold"])
        self.assertEqual(group["need_more_to_20"], 10)
        self.assertEqual(len(domains), 2)
        self.assertEqual({domain["gap_mm"] for domain in domains}, {"20", "30"})
        for domain in domains:
            self.assertEqual(domain["n_qualified"], 10)
            self.assertFalse(domain["meets_threshold"])
            self.assertEqual(domain["need_more_to_20"], 10)

        # 10 PC95 + 10 PC44 at the same gap: named materials are separate domains.
        records = []
        for index in range(20):
            add_em_record(
                records,
                index,
                condition=base_condition(
                    N=5 + index,
                    ferMat="PC95" if index < 10 else "PC44",
                ),
            )
        samples, groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["n_fit_eligible"], 20)
        self.assertEqual(group["n_qualified"], 10)
        self.assertFalse(group["meets_threshold"])
        self.assertEqual(group["need_more_to_20"], 10)
        self.assertEqual(len(domains), 2)
        self.assertEqual(len({domain["material_signature"] for domain in domains}), 2)
        for domain in domains:
            self.assertEqual(domain["n_qualified"], 10)
            self.assertFalse(domain["meets_threshold"])
            self.assertEqual(domain["need_more_to_20"], 10)

    def test_aluminum_material_and_conductivity_differences_must_not_pool(self):
        # Counterexample probes for material_signature().
        cases = {
            "aluminum_conductivity": {"aluSig": 100000.0},
            "aluminum_material_name": {"aluMat": "Al-1100"},
        }
        for label, second_half in cases.items():
            with self.subTest(case=label):
                records = []
                for index in range(20):
                    overrides = {} if index < 10 else second_half
                    add_em_record(
                        records,
                        index,
                        condition=base_condition(N=5 + index, **overrides),
                    )
                samples, groups, domains, *_ = run_pipeline(records)
                self.assertEqual(len(samples), 20)
                self.assertEqual(len(groups), 1)
                group = groups[0]
                self.assertEqual(
                    group["n_qualified"],
                    10,
                    msg=f"{label}: distinct aluminum properties must not pool to 20",
                )
                self.assertFalse(group["meets_threshold"])
                self.assertEqual(group["need_more_to_20"], 10)
                self.assertEqual(len(domains), 2)
                for domain in domains:
                    self.assertEqual(domain["n_qualified"], 10)
                    self.assertFalse(domain["meets_threshold"])
                    self.assertEqual(domain["need_more_to_20"], 10)

    def test_same_ferrite_name_with_different_permeability_must_not_pool(self):
        # Counterexample probe: fer_material is emitted but fer_mu is ignored
        # whenever a material name is present, so conflicting permeability
        # conditions share one domain and can fill the 20-sample threshold.
        records = []
        for index in range(20):
            fer_mu = 3300.0 if index < 10 else 900.0
            add_em_record(
                records,
                index,
                condition=base_condition(N=5 + index, ferMat="PC95", ferMu=fer_mu),
            )
        samples, groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(
            group["n_qualified"],
            10,
            msg="same ferrite label with different permeability must not pool to 20",
        )
        self.assertFalse(group["meets_threshold"])
        self.assertFalse(group["partition_capacity_ready"])
        self.assertEqual(group["need_more_to_20"], 10)
        for domain in domains:
            self.assertLess(domain["n_qualified"], 20)
            self.assertFalse(domain["meets_threshold"])
            self.assertFalse(domain["partition_capacity_ready"])

    def test_measured_unlocked_and_unknown_convergence_are_excluded(self):
        records = []
        for index in range(17):
            add_em_record(
                records,
                index,
                condition=base_condition(N=5 + index),
                source_type="seed_projects",
                locked=True,
            )
        # Explicitly unlocked project run.
        add_em_record(
            records,
            17,
            condition=base_condition(N=22),
            source_type="seed_projects",
            locked=False,
        )
        # Locked project run whose convergence is not confirmed (empty quality).
        add_em_record(
            records,
            18,
            condition=base_condition(N=23),
            source_type="seed_projects",
            locked=True,
            quality={},
        )
        # Measured-only validation record in the same raw fixture batch.
        add_em_record(
            records,
            19,
            condition=base_condition(shape="circ", OD=100.0, ID=60.0, N=12, gap=30.0),
            category="measured_only",
            source_type="validation_measured",
            observed_L=31.0,
            analytic_L=38.0,
            version="v1",
            locked=True,
        )
        samples, groups, domains, thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        by_label = {sample["provenance"][0]["label"]: sample for sample in samples}
        self.assertEqual(len(by_label), 20)

        valid_samples = [by_label[f"run-{index}"] for index in range(17)]
        self.assertTrue(all(sample["fit_eligible"] for sample in valid_samples))
        unlocked = by_label["run-17"]
        self.assertIn("not_final", unlocked["issues"])
        self.assertFalse(unlocked["fit_eligible"])
        self.assertFalse(unlocked["holdout_eligible"])
        self.assertEqual(unlocked["fit_metrics"], [])
        unknown = by_label["run-18"]
        self.assertIn("unconfirmed_convergence", unknown["issues"])
        self.assertFalse(unknown["fit_eligible"])
        self.assertFalse(unknown["holdout_eligible"])
        self.assertEqual(unknown["fit_metrics"], [])
        measured = by_label["run-19"]
        self.assertIn("measured_only", measured["issues"])
        self.assertFalse(measured["fit_eligible"])
        self.assertFalse(measured["holdout_eligible"])
        self.assertEqual(measured["fit_metrics"], [])

        em_groups = [
            group for group in groups
            if group["source_type"] == "seed_projects" and group["category"] == "em_solver"
        ]
        measured_groups = [
            group for group in groups
            if group["source_type"] == "validation_measured"
            and group["category"] == "measured_only"
        ]
        self.assertEqual(len(em_groups), 1)
        self.assertEqual(len(measured_groups), 1)
        em_group = em_groups[0]
        self.assertEqual(em_group["n_independent"], 19)
        self.assertEqual(em_group["n_fit_eligible"], 17)
        self.assertEqual(em_group["n_holdout_eligible"], 17)
        self.assertEqual(em_group["n_qualified"], 17)
        self.assertEqual(em_group["n_holdout_candidates"], 17)
        self.assertFalse(em_group["meets_threshold"])
        self.assertFalse(em_group["partition_capacity_ready"])
        self.assertEqual(em_group["need_more_to_20"], 3)
        self.assertEqual(em_group["need_more_holdout_to_5"], 0)
        self.assertFalse(em_group["actually_partitioned"])
        self.assertEqual(em_group["issue_counts"].get("not_final"), 1)
        self.assertEqual(
            em_group["issue_counts"].get("unconfirmed_convergence"), 1
        )
        for excluded in (unlocked, unknown, measured):
            self.assertNotIn(excluded["sample_id"], em_group["qualified_sample_ids"])
            self.assertNotIn(excluded["sample_id"], em_group["holdout_candidate_ids"])
        self.assertEqual(len(set(em_group["qualified_sample_ids"])), 17)
        self.assertTrue(set(em_group["qualified_sample_ids"]).issubset(
            {sample["sample_id"] for sample in valid_samples}
        ))

        measured_group = measured_groups[0]
        self.assertEqual(measured_group["n_independent"], 1)
        self.assertEqual(measured_group["n_fit_eligible"], 0)
        self.assertEqual(measured_group["n_holdout_eligible"], 0)
        self.assertEqual(measured_group["n_qualified"], 0)
        self.assertEqual(measured_group["n_holdout_candidates"], 0)
        self.assertFalse(measured_group["meets_threshold"])
        self.assertFalse(measured_group["partition_capacity_ready"])
        self.assertEqual(measured_group["need_more_to_20"], 20)
        self.assertFalse(measured_group["actually_partitioned"])

        em_domains = [domain for domain in domains if domain["category"] == "em_solver"]
        measured_domains = [
            domain for domain in domains if domain["category"] == "measured_only"
        ]
        self.assertEqual(len(em_domains), 1)
        self.assertEqual(em_domains[0]["n_independent"], 19)
        self.assertEqual(em_domains[0]["n_qualified"], 17)
        self.assertFalse(em_domains[0]["meets_threshold"])
        self.assertEqual(em_domains[0]["need_more_to_20"], 3)
        self.assertEqual(len(measured_domains), 1)
        self.assertEqual(measured_domains[0]["n_qualified"], 0)
        self.assertFalse(measured_domains[0]["meets_threshold"])
        self.assertEqual(measured_domains[0]["need_more_to_20"], 20)
        self.assertEqual(thermal, [])

    def test_single_side_only_self_inductance_L_counts(self):
        for side in ("tx", "rx"):
            with self.subTest(side=side, case="all metrics present"):
                records = []
                add_em_record(
                    records,
                    0,
                    condition=base_condition(N=5),
                    side=side,
                    observed_extra={"M": 3.0, "k": 0.3},
                    analytic_extra={"M": 3.1, "k": 0.31},
                )
                samples, groups, domains, *_ = run_pipeline(records)
                self.assertEqual(samples[0]["fit_metrics"], ["L"])
                self.assertTrue(samples[0]["fit_eligible"])
                self.assertEqual(groups[0]["n_qualified"], 1)
                self.assertEqual(groups[0]["qualified_metric"], "L")
                self.assertEqual(domains[0]["qualified_metric"], "L")

            with self.subTest(side=side, case="19 M-only plus 1 L"):
                records = []
                for index in range(19):
                    add_em_record(
                        records,
                        index,
                        condition=base_condition(N=5 + index),
                        side=side,
                        observed_L=None,
                        analytic_L=None,
                        observed_extra={"M": 4.0 + index},
                        analytic_extra={"M": 3.5 + index},
                    )
                add_em_record(
                    records,
                    19,
                    condition=base_condition(N=24),
                    side=side,
                )
                samples, groups, domains, *_ = run_pipeline(records)
                self.assertEqual(len(samples), 20)
                m_only = [
                    sample for sample in samples
                    if sample["comparable_metrics"] == ["M"]
                ]
                self.assertEqual(len(m_only), 19)
                for sample in m_only:
                    self.assertEqual(sample["fit_metrics"], [])
                    self.assertFalse(sample["fit_eligible"])
                    self.assertFalse(sample["holdout_eligible"])
                    self.assertIn("unpaired_evidence", sample["issues"])
                l_only = [
                    sample for sample in samples
                    if sample["fit_metrics"] == ["L"]
                ]
                self.assertEqual(len(l_only), 1)
                self.assertEqual(len(groups), 1)
                group = groups[0]
                self.assertEqual(group["n_independent"], 20)
                self.assertEqual(group["n_fit_eligible"], 1)
                self.assertEqual(group["n_holdout_eligible"], 1)
                self.assertEqual(group["n_qualified"], 1)
                self.assertEqual(group["n_holdout_candidates"], 1)
                self.assertEqual(group["qualified_metric"], "L")
                self.assertFalse(group["meets_threshold"])
                self.assertFalse(group["partition_capacity_ready"])
                self.assertEqual(group["need_more_to_20"], 19)
                self.assertEqual(group["qualified_sample_ids"], [l_only[0]["sample_id"]])
                self.assertEqual(len(domains), 1)
                self.assertEqual(domains[0]["n_qualified"], 1)
                self.assertEqual(domains[0]["qualified_metric"], "L")
                self.assertFalse(domains[0]["meets_threshold"])
                self.assertEqual(domains[0]["need_more_to_20"], 19)

        # Control: M is allowed only when the record is not single-sided.
        records = []
        add_em_record(
            records,
            0,
            condition=base_condition(N=5),
            side="both_linked",
            observed_L=None,
            analytic_L=None,
            observed_extra={"M": 4.0},
            analytic_extra={"M": 3.5},
        )
        samples, groups, *_ = run_pipeline(records)
        self.assertEqual(samples[0]["fit_metrics"], ["M"])
        self.assertTrue(samples[0]["fit_eligible"])
        self.assertEqual(groups[0]["qualified_metric"], "M")


if __name__ == "__main__":
    unittest.main(verbosity=2)
