"""Application-managed external tools."""


class ToolError(RuntimeError):
    """A tool could not be used or did not produce a valid result."""


class ToolUnavailable(ToolError):
    """A tool is missing, unverifiable, unsupported or cannot start."""


class ToolRejected(ToolUnavailable):
    """Downloaded tool bytes failed pinned verification."""


class ToolFailure(ToolError):
    """A tool rejected input, failed or exceeded a bound."""


class ToolLimitExceeded(ToolFailure):
    """A tool stopped at an enforced time or output-size limit."""


class ToolCancelled(ToolError):
    """The caller cancelled; no result was accepted."""
