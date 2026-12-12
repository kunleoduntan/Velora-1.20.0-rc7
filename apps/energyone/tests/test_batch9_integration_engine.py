import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energyone.services.erp_adapter import (
    validate_mapping, build_target_values, calculate_retry_delay, _retry_is_due, make_idempotency_key,
    validate_outbox_payload,
)

class IntegrationEngineTests(unittest.TestCase):
    def mapping(self, **overrides):
        base = {"integration_event":"Forecourt Meter Reading", "target_doctype":"Journal Entry Voucher",
                "target_field":"narration", "source_field":"remarks", "mapping_type":"Direct"}
        base.update(overrides)
        return base

    def test_direct_mapping(self):
        target, values = build_target_values([self.mapping()], {"remarks":"Forecourt measurement"})
        self.assertEqual(target, "Journal Entry Voucher")
        self.assertEqual(values["narration"], "Forecourt measurement")

    def test_constant_mapping(self):
        target, values = build_target_values([self.mapping(mapping_type="Constant", constant_value="AUTO")], {})
        self.assertEqual(values["narration"], "AUTO")

    def test_lookup_mapping(self):
        m = self.mapping(mapping_type="Lookup", lookup_json='{"Cash":"CASH-ACCOUNT","Card":"CARD-ACCOUNT","default":"CLEARING"}', target_field="account")
        _, values = build_target_values([m], {"tender":"Card"})
        self.assertEqual(values["account"], "CLEARING")

    def test_transform_whitelist(self):
        m = self.mapping(mapping_type="Transform", transform_key="uppercase")
        _, values = build_target_values([m], {"remarks":"forecourt measurement"})
        self.assertEqual(values["narration"], "FORECOURT MEASUREMENT")

    def test_reject_unapproved_transform(self):
        with self.assertRaises(ValueError):
            validate_mapping(self.mapping(mapping_type="Transform", transform_key="arbitrary_python"))

    def test_reject_multiple_target_doctypes(self):
        m2 = self.mapping(target_doctype="Journal Entry", target_field="customer")
        with self.assertRaises(ValueError):
            build_target_values([self.mapping(), m2], {})

    def test_reject_duplicate_target_field(self):
        with self.assertRaises(ValueError):
            build_target_values([self.mapping(), self.mapping(source_field="other")], {"remarks":"x"})

    def test_retry_backoff(self):
        self.assertEqual([calculate_retry_delay(n) for n in range(1, 5)], [60, 120, 240, 480])
        self.assertEqual(calculate_retry_delay(30), 86400)

    def test_retry_due_datetime_and_string(self):
        from datetime import datetime, timezone, timedelta
        now = datetime.now(timezone.utc)
        self.assertTrue(_retry_is_due(now - timedelta(seconds=1), now))
        self.assertFalse(_retry_is_due(now + timedelta(seconds=1), now))
        self.assertFalse(_retry_is_due((now + timedelta(seconds=10)).isoformat(), now))

    def test_payload_and_idempotency(self):
        self.assertEqual(validate_outbox_payload({"x":1}), '{"x":1}')
        self.assertEqual(make_idempotency_key("Meter Reading", "S-1", "Forecourt Meter Reading"), "Meter Reading|S-1|Forecourt Meter Reading|")

if __name__ == "__main__": unittest.main()
