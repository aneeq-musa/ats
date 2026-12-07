import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

def load_audit():
    path = Path(__file__).resolve().parents[2] / "scripts" / "audit_instrument_identity.py"
    spec = importlib.util.spec_from_file_location("identity_audit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IdentityAuditTest(unittest.TestCase):
    def test_rejects_metacharacters_before_invoking_docker(self):
        module = load_audit()
        with patch.object(module.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                module.audit("AAPL'; DROP TABLE instruments; --")
            run.assert_not_called()

    def test_read_only_transaction_returns_distinct_records(self):
        module = load_audit()
        result = [{"instrument": {"instrument_id": "one"}}, {"instrument": {"instrument_id": "two"}}]
        with patch.object(module.subprocess, "run") as run:
            run.return_value.stdout = json.dumps(result)
            self.assertEqual(module.audit("aapl"), result)
            args, kwargs = run.call_args
            self.assertIn("ticker=AAPL", args[0])
            self.assertIn("BEGIN READ ONLY;", kwargs["input"])
            self.assertIn("ON_ERROR_STOP=1", args[0])


if __name__ == "__main__":
    unittest.main()
