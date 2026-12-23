"""Muteinous application package.

Production functionality is introduced in subsequent implementation issues.
"""

import os

# Covers upstream 1DS builds (non-Windows official builds or a future Windows
# upgrade); the current Windows DLLs do not read this setting.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
# Internal upstream test setting, used by maintainer decision to stop the
# 1.32.0 Windows provider registering; re-check it at every ONNX Runtime upgrade.
os.environ["ORT_RUNNING_UNIT_TESTS"] = "1"
