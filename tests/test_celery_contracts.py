#!/usr/bin/env python3
"""Run inside the PBMS Celery containers to validate worker/beat registrations."""
import importlib.util
import unittest


HAS_WORKER = importlib.util.find_spec("openg2p_bg_task_celery_workers") is not None
HAS_BEAT = importlib.util.find_spec("openg2p_bg_task_celery_beat_producers") is not None


class CeleryContractTests(unittest.TestCase):
    @unittest.skipUnless(HAS_BEAT, "Beat producer package is not installed in this container")
    def test_beat_schedule_contains_all_processing_stages(self):
        from openg2p_bg_task_celery_beat_producers.app import celery_app

        schedule = celery_app.conf.beat_schedule
        expected = {
            "beneficiary_list_beat_producer",
            "entitlement_beat_producer",
            "entitlement_summary_beat_producer",
            "disbursement_envelope_creation_beat_producer",
            "disbursement_batch_creation_beat_producer",
            "disbursement_beat_producer",
        }
        self.assertTrue(expected.issubset(schedule.keys()), f"Missing beat entries: {expected - set(schedule)}")
        for name in expected:
            self.assertGreater(schedule[name]["schedule"], 0, name)

    @unittest.skipUnless(HAS_WORKER, "Worker package is not installed in this container")
    def test_disbursement_queries_bind_approved_registrant_ids(self):
        from sqlalchemy import text
        from openg2p_bg_task_celery_workers.helpers.query_helper import (
            construct_eligibility_query,
            construct_priority_query,
            filter_eligibility_query,
        )

        approved_ids = ["ref-001", "ref-002' OR 1=1 --"]
        base = text("SELECT internal_record_id FROM g2p_register_refugees WHERE gender='FEMALE'")
        filtered = filter_eligibility_query(base, approved_ids)
        self.assertIn("IN :registrant_ids", filtered.text)
        self.assertNotIn("ref-002", filtered.text)
        self.assertEqual(filtered._bindparams["registrant_ids"].value, approved_ids)

        priority = construct_priority_query(
            ["SELECT internal_record_id FROM g2p_register_refugees WHERE gender='FEMALE'"],
            approved_ids,
        )
        self.assertIn("IN :registrant_ids", priority.text)
        self.assertNotIn("ref-002", priority.text)
        self.assertEqual(priority._bindparams["registrant_ids"].value, approved_ids)

        combined = construct_eligibility_query([
            (None, "NONE"),
            ("SELECT internal_record_id FROM g2p_register_refugees WHERE gender='FEMALE'", "NONE"),
        ])
        self.assertIn("SELECT internal_record_id", combined.text)
        with self.assertRaises(ValueError):
            filter_eligibility_query(base, [])

    @unittest.skipUnless(HAS_WORKER, "Worker package is not installed in this container")
    def test_worker_tasks_are_registered(self):
        from openg2p_bg_task_celery_workers.app import celery_app

        celery_app.loader.import_default_modules()
        expected = {
            "beneficiary_list_worker",
            "entitlement_worker",
            "entitlement_summary_worker",
            "disbursement_envelope_creation_worker",
            "disbursement_batch_creation_worker",
            "disbursement_worker",
        }
        registered = set(celery_app.tasks.keys())
        self.assertTrue(expected.issubset(registered), f"Missing worker tasks: {expected - set(registered)}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
