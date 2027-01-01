"""Errors shared by game file-format readers."""


class UnsupportedFormat(ValueError):
    """The file uses a native variant not established by available evidence."""


class DecodeFailed(UnsupportedFormat):
    """The decoder refused, failed, or returned mismatching output.

    This alone does not prove the file is damaged.
    """


class KeyRequired(UnsupportedFormat):
    """Encrypted content requires a user-supplied key."""


class IncorrectKey(UnsupportedFormat):
    """The supplied key is incorrect or cannot verify supported decryption."""


class SkippedContent(UnsupportedFormat):
    """Recognised content with nothing to inspect: noted, not a failure."""


class MalformedFormat(ValueError):
    """The supported structure is invalid or incomplete."""


class DecoderUnavailable(UnsupportedFormat):
    """A required external decoder is unavailable for this format."""


class IncompleteMedia(MalformedFormat):
    """Declared audio data extends beyond the available source bytes."""


class ReadCancelled(RuntimeError):
    """The caller cancelled reading; no complete result may be accepted."""
