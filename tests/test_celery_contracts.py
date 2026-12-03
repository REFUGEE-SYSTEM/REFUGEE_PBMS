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
