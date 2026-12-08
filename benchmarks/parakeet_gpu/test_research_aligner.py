"""Research-only NeMo aligner selection stays pinned and explicit."""

from __future__ import annotations

import unittest

from research_aligner import NEMO_INT8, nemo_int8_backend


class ResearchAlignerTests(unittest.TestCase):
    def test_backend_uses_the_pinned_int8_model_revision_and_artifacts(self) -> None:
        backend = nemo_int8_backend()

        self.assertEqual(backend.manifest, NEMO_INT8)
        self.assertEqual(
            backend.manifest.revision,
            "4b77ce39fd7da7f1c6ea3418f97c20a4306b2145",
        )
        self.assertEqual(
            {item.local_filename for item in backend.manifest.files},
            {"model.int8.onnx", "tokens.txt", "bpe.vocab"},
        )
        self.assertEqual(backend.manifest.role, "aligner")


if __name__ == "__main__":
    unittest.main()
