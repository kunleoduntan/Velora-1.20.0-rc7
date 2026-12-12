import json
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energyone.services.erp_adapter import validate_mapping, make_idempotency_key, validate_outbox_payload

class AdapterServiceTests(unittest.TestCase):
    def test_mapping_required_fields(self):
        with self.assertRaises(ValueError):
            validate_mapping({})
    def test_mapping_valid(self):
        self.assertTrue(validate_mapping({"integration_event":"Forecourt Meter Reading","target_doctype":"Journal Entry","target_field":"customer","source_field":"customer","is_active":True}))
    def test_idempotency_stable(self):
        key = make_idempotency_key("Meter Reading", "SALE-1", "Forecourt Meter Reading")
        self.assertEqual(key, "Meter Reading|SALE-1|Forecourt Meter Reading|")
        self.assertEqual(key, make_idempotency_key("Meter Reading", "SALE-1", "Forecourt Meter Reading"))
    def test_idempotency_requires_source(self):
        with self.assertRaises(ValueError):
            make_idempotency_key("", "", "")
    def test_payload_json_normalized(self):
        self.assertEqual(validate_outbox_payload({"b":2,"a":1}), '{"a":1,"b":2}')
    def test_payload_rejects_scalar(self):
        with self.assertRaises(ValueError):
            validate_outbox_payload(12)
    def test_payload_rejects_bad_json(self):
        with self.assertRaises(ValueError):
            validate_outbox_payload('{bad')

if __name__ == '__main__': unittest.main()
