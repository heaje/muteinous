"""Errors shared by game file-format readers."""


class UnsupportedFormat(ValueError):
    """The file uses a native variant not established by available evidence."""


class MalformedFormat(ValueError):
    """The supported structure is invalid or incomplete."""


class DecoderUnavailable(UnsupportedFormat):
    """A required external decoder is unavailable for this format."""


class IncompleteMedia(MalformedFormat):
    """Declared audio data extends beyond the available source bytes."""


class ReadCancelled(RuntimeError):
    """The caller cancelled reading; no complete result may be accepted."""
