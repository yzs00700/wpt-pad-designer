# -*- coding: utf-8 -*-
"""Frequency must be part of the qualified sample domain key.

Synthetic in-memory fixtures only: no file, solver or user-data access.
"""
from __future__ import annotations

import unittest

if __package__:
    from .test_audit_calibration import add_em_record, base_condition, run_pipeline
else:
    from test_audit_calibration import add_em_record, base_condition, run_pipeline

import audit_calibration as audit


def records_with_freqs(freqs):
    """20 distinct-N synthetic em_solver records sharing gap/material/version."""
    records = []
    for index, freq in enumerate(freqs):
        condition = base_condition(N=5 + index)
        if freq is None:
            condition.pop("freq", None)
        else:
            condition["freq"] = freq
        add_em_record(
            records,
            index,
            job_id=f"job-freq-{index}",
            req_hash=f"req-freq-{index}",
            res_hash=f"res-freq-{index}",
            condition=condition,
            version="v1",
        )
    return records


class FrequencyDomainTests(unittest.TestCase):
    def test_domain_key_shape_keeps_gap_and_material_positions(self):
        sample = {
            "source_type": "synthetic_3d",
            "structure": "sq",
            "side_scope": "tx",
            "category": "em_solver",
            "condition": audit.build_condition(base_condition()),
        }
        key = audit.sample_domain_key(sample)
        self.assertEqual(len(key), 7)
        self.assertEqual(key[4], "20")
        self.assertEqual(key[5], audit.material_signature(sample["condition"]))
        self.assertEqual(key[6], "85000.0")

    def test_ten_plus_ten_different_frequencies_cannot_reach_20(self):
        records = records_with_freqs([85000.0] * 10 + [100000.0] * 10)
        samples, groups, domains, _thermal, _meta = run_pipeline(records)
        self.assertEqual(len(samples), 20)
        self.assertEqual(len(domains), 2)
        self.assertEqual(sorted(d["n_qualified"] for d in domains), [10, 10])
        for domain in domains:
            self.assertFalse(domain["meets_threshold"])
            self.assertEqual(domain["need_more_to_20"], 10)
        self.assertFalse(groups[0]["meets_threshold"])
        self.assertEqual(groups[0]["n_qualified"], 10)

    def test_missing_frequency_is_a_separate_domain(self):
        records = records_with_freqs([None] * 10 + [85000.0] * 10)
        _samples, _groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(domains), 2)
        self.assertEqual(sorted(d["n_qualified"] for d in domains), [10, 10])
        self.assertEqual(sorted(d["frequency_hz"] for d in domains), ["85000.0", "n/a"])
        for domain in domains:
            self.assertFalse(domain["meets_threshold"])

    def test_display_rounding_does_not_merge_frequencies(self):
        a, b = 85000.0001, 85000.0002
        self.assertEqual(f"{a / 1000.0:g}", f"{b / 1000.0:g}")
        records = records_with_freqs([a] * 10 + [b] * 10)
        _samples, _groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(domains), 2)
        self.assertEqual(sorted(d["n_qualified"] for d in domains), [10, 10])
        self.assertEqual(len({d["frequency_hz"] for d in domains}), 2)
        for domain in domains:
            self.assertFalse(domain["meets_threshold"])

    def test_numerically_equal_frequencies_are_not_split(self):
        records = records_with_freqs([85000, 85000.0] * 10)
        _samples, _groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0]["n_qualified"], 20)
        self.assertTrue(domains[0]["meets_threshold"])
        self.assertEqual(domains[0]["need_more_to_20"], 0)

    def test_single_frequency_20_still_qualifies(self):
        records = records_with_freqs([85000.0] * 20)
        _samples, _groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0]["n_qualified"], 20)
        self.assertTrue(domains[0]["meets_threshold"])
        self.assertTrue(domains[0]["partition_capacity_ready"])
        self.assertEqual(domains[0]["need_more_to_20"], 0)

    def test_gap_and_material_domains_are_unchanged(self):
        records = []
        for index in range(20):
            gap = 20.0 if index < 10 else 30.0
            add_em_record(
                records,
                index,
                job_id=f"job-gap-{index}",
                req_hash=f"req-gap-{index}",
                res_hash=f"res-gap-{index}",
                condition=base_condition(N=5 + index, gap=gap),
                version="v1",
            )
        _samples, _groups, domains, *_ = run_pipeline(records)
        self.assertEqual(len(domains), 2)
        self.assertEqual({d["gap_mm"] for d in domains}, {"20", "30"})
        self.assertEqual(len({d["material_signature"] for d in domains}), 1)
        self.assertEqual({d["frequency_hz"] for d in domains}, {"85000.0"})
        for domain in domains:
            self.assertEqual(domain["n_qualified"], 10)

    def test_json_and_markdown_domains_are_traceable_by_frequency(self):
        records = records_with_freqs([85000.0] * 10 + [100000.0] * 10)
        samples, groups, domains, thermal, meta = run_pipeline(records)
        meta.update({
            "validation_files": [],
            "seed_files": [],
            "request_only": [],
            "no_run_projects": [],
        })
        payload = {
            "summary": audit.build_summary(records, samples, meta, groups, domains, thermal),
            "samples": samples,
            "groups": groups,
            "domain_groups": domains,
            "thermal_groups": thermal,
            "errors": [],
            "missing_plan": audit.build_missing_plan(groups),
            "meta": meta,
            "anomalies": meta["anomalies"],
        }
        text = audit.build_markdown(payload)
        self.assertIn("频率", text)
        self.assertIn("域分层（去重后）", text)
        section = text.split("域分层（去重后）", 1)[1].split("## ", 1)[0]
        self.assertIn("85000", section)
        self.assertIn("100000", section)
        self.assertEqual({d["frequency_hz"] for d in domains}, {"85000.0", "100000.0"})


if __name__ == "__main__":
    unittest.main()
