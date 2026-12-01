import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from run_staging_smoke import run_with_retries


class StagingSmokeRetryTests(unittest.TestCase):
    def test_returns_on_first_success(self):
        runner = Mock(return_value=SimpleNamespace(returncode=0))
        sleeper = Mock()
        self.assertEqual(run_with_retries(["check"], runner=runner, sleeper=sleeper), 0)
        runner.assert_called_once_with(["check"], check=False)
        sleeper.assert_not_called()

    def test_retries_transient_failure_then_succeeds(self):
        runner = Mock(side_effect=[
            SimpleNamespace(returncode=1),
            SimpleNamespace(returncode=1),
            SimpleNamespace(returncode=0),
        ])
        sleeper = Mock()
        self.assertEqual(
            run_with_retries(["check"], attempts=4, delay_seconds=3, runner=runner, sleeper=sleeper),
            0,
        )
        self.assertEqual(runner.call_count, 3)
        self.assertEqual(sleeper.call_count, 2)
        sleeper.assert_called_with(3)

    def test_returns_failure_after_exhausting_attempts(self):
        runner = Mock(return_value=SimpleNamespace(returncode=7))
        sleeper = Mock()
        self.assertEqual(
            run_with_retries(["check"], attempts=3, runner=runner, sleeper=sleeper),
            7,
        )
        self.assertEqual(runner.call_count, 3)
        self.assertEqual(sleeper.call_count, 2)

    def test_zero_exit_code_is_required(self):
        runner = Mock(return_value=SimpleNamespace(returncode=2))
        self.assertNotEqual(run_with_retries(["check"], attempts=1, runner=runner), 0)


if __name__ == "__main__":
    unittest.main()
