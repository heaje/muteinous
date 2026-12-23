"""Muteinous application package.

Production functionality is introduced in subsequent implementation issues.
"""

import os

# Covers upstream 1DS builds (non-Windows official builds or a future Windows
# upgrade); the current Windows DLLs do not read this setting.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
