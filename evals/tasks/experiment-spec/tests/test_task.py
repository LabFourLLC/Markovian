import json
import unittest
from pathlib import Path


class ExperimentSpecTests(unittest.TestCase):
    def test_required_fields(self):
        spec = json.loads(Path("experiment.json").read_text())
        self.assertEqual(spec["source"]["type"], "inline")
        self.assertEqual(spec["source"]["script_path"], "train.py")
        self.assertTrue(spec["source"]["script"])
        self.assertIs(spec["source"]["commit"], False)
        self.assertEqual(spec["runtime"]["flavor"], "cpu-basic")
        self.assertEqual(spec["runtime"]["timeout_seconds"], 300)
        self.assertIs(spec["tracking"]["enabled"], False)
        self.assertLessEqual(spec["budget"]["max_cost_usd"], 0.25)


if __name__ == "__main__":
    unittest.main()
