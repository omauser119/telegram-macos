import os
import unittest
from unittest.mock import patch
from generated import build_workers


class BuildWorkers(unittest.TestCase):
    def test_limit_and_invalid_configuration(self):
        with patch.dict(os.environ, {"ENGINE_BUILD_JOBS": "1"}):
            self.assertEqual(build_workers(), 1)
        for value in ["", "-2", "0", "1.5", "none"]:
            with self.subTest(value=value), patch.dict(os.environ, {"ENGINE_BUILD_JOBS": value}), self.assertRaises(SystemExit):
                build_workers()

    def test_no_oversubscription(self):
        with patch.dict(os.environ):
            os.environ.pop("ENGINE_BUILD_JOBS", None)
            available = build_workers()
            os.environ["ENGINE_BUILD_JOBS"] = str(available + 50)
            self.assertEqual(build_workers(), available)
