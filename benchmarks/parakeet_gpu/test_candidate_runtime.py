"""Session-option contract for the local CPU decoder experiment."""

from __future__ import annotations

import unittest

from candidate_runtime import _session_options


class SessionOptionTests(unittest.TestCase):
    def test_cpu_session_thread_limit_and_no_spinning_are_configured(self) -> None:
        class Options:
            def __init__(self):
                self.entries = {}

            def add_session_config_entry(self, key, value):
                self.entries[key] = value

        class Runtime:
            SessionOptions = Options

        for threads in (1, 2):
            options = _session_options(Runtime, threads)

            self.assertEqual(options.intra_op_num_threads, threads)
            self.assertEqual(options.inter_op_num_threads, 1)
            self.assertEqual(options.entries["session.intra_op.allow_spinning"], "0")


if __name__ == "__main__":
    unittest.main()
