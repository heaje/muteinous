"""Errors shared by game file-format readers."""


class UnsupportedFormat(ValueError):
    """The file uses a native variant not established by available evidence."""


class MalformedFormat(ValueError):
    """The supported structure is invalid or incomplete."""


class ReadCancelled(RuntimeError):
    """The caller cancelled reading; no complete result may be accepted."""
