"""Application-managed external tools."""


class ToolError(RuntimeError):
    """A tool could not be used or did not produce a valid result."""


class ToolUnavailable(ToolError):
    """A tool is missing, unverifiable, unsupported or cannot start."""


class ToolFailure(ToolError):
    """A tool rejected input, failed or exceeded a bound."""


class ToolCancelled(ToolError):
    """The caller cancelled; no result was accepted."""
