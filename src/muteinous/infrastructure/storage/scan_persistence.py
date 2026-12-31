"""Application-owned scan persistence over the immutable result store.

Loaded payloads are historical evidence, never an assertion of source freshness.
The caller establishes the original context and synchronizes generation changes
with publication as required by ResultStore.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    FilteringSignature,
)
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.infrastructure.jobs.queue import JobSnapshot, JobState

from ._filesystem import StorageError, canonical_json, digest, read_json
from .bundles import ResultIdentity, ResultStore, Selection, SelectionState
from .edit_basis_payloads import decode_edit_basis, edit_basis_value
from .filtering_payloads import decode_filtering, filtering_value
from .scan_payloads import decode_scan, decode_speech, scan_value, speech_value

if TYPE_CHECKING:
    from muteinous.infrastructure.sources.scheduled import OriginalCheck

Freshness = Callable[[], bool]
_PAYLOAD = "result.json"
_STAMP = "stamp.bin"


def _context(provider: str, source_id: str) -> str:
    if not provider or not source_id:
        raise ValueError("Verified original context is required")
    return canonical_json([provider, source_id]).decode()


def _key(kind: str, context: str) -> str:
    return kind + "-" + digest(context.encode())[: 63 - len(kind)]


def _require_current(is_current: Freshness) -> None:
    if is_current() is not True:
        raise StorageError("Original context or result generation is not current")


def _allocation(directory: Path) -> str:
    raw = (directory / _PAYLOAD).read_bytes()
    value = read_json(raw)
    try:
        content_id = value["content_id"]
        if (
            not isinstance(content_id, str)
            or not content_id.startswith("provisional:")
            or str(UUID(content_id.removeprefix("provisional:")))
            != content_id.removeprefix("provisional:")
            or canonical_json({"schema": 1, "content_id": content_id}) != raw
        ):
            raise ValueError("Invalid allocation")
    except (KeyError, ValueError) as exc:
        raise StorageError("Invalid provisional namespace allocation") from exc
    return content_id


def allocate_namespace(
    store: ResultStore,
    provider: str,
    source_id: str,
    *,
    is_original: Freshness,
) -> str:
    """Retain one opaque allocation for a caller-verified original context.

    An unreadable allocation is not silently replaced. Concurrent allocation
    attempts use the existing expected-selection guard; retry explicitly on
    a superseded refusal. No cross-context equivalence is inferred.
    """
    _require_current(is_original)
    source = _context(provider, source_id)
    key = _key("namespace", source)
    expected = store.selection(key)
    if expected is not None:
        identity = store.current_identity(key)
        if (
            identity is None
            or identity.source != source
            or identity.configuration != "namespace-v1"
        ):
            raise StorageError("Namespace identity differs from original context")

        expected_content = identity.generation

        def validate(directory: Path) -> None:
            if _allocation(directory) != expected_content:
                raise StorageError("Namespace allocation does not match its identity")

        with store.open_current(key, identity, validate_domain=validate) as path:
            content_id = _allocation(path)
        _require_current(is_original)
        return content_id

    content_id = f"provisional:{uuid4()}"
    identity = ResultIdentity(source, "namespace-v1", content_id)
    raw = canonical_json({"schema": 1, "content_id": content_id})

    def validate_new(directory: Path) -> None:
        if _allocation(directory) != content_id:
            raise StorageError("Namespace allocation does not match its identity")

    with store.stage(content_id, minimum_bytes=len(raw)) as area:
        (area.path / _PAYLOAD).write_bytes(raw)
        store.publish(
            area,
            key,
            identity,
            expected=expected,
            is_current=is_original,
            validate_domain=validate_new,
        )
    return content_id


@dataclass(frozen=True, slots=True)
class ProvisionalNamespace:
    """Plugin-issued provisional namespace for one verified original context.

    The caller retains this allocation across rescans of that context. No
    automatic cross-context equivalence is established by this token.
    """

    provider: str
    source_id: str
    content_id: str = field(
        default_factory=lambda: f"provisional:{uuid4()}", init=False
    )

    @classmethod
    def for_original(
        cls,
        store: ResultStore,
        provider: str,
        source_id: str,
        root: Path,
        check_original: OriginalCheck,
    ) -> ProvisionalNamespace:
        """Restore the durable allocation for an explicitly verified context."""
        namespace = cls(provider, source_id)
        content_id = allocate_namespace(
            store,
            provider,
            source_id,
            is_original=lambda: check_original(provider, source_id, root) is None,
        )
        object.__setattr__(namespace, "content_id", content_id)
        return namespace


class ScanPersistence:
    """Separate current scan, speech, filtering, and edit-basis bundles."""

    def __init__(
        self, store: ResultStore, provider: str, source_id: str, content_id: str
    ) -> None:
        self.store = store
        self.provider = provider
        self.source_id = source_id
        self.content_id = content_id
        context = _context(provider, source_id)
        self._source = canonical_json([provider, source_id, content_id]).decode()
        self._scan = _key("scan", context)
        self._speech = _key("speech", context)
        self._filtering = _key("filtering", context)
        self._edit_basis = _key("edit-basis", context)

    def scan_selection(self) -> SelectionState:
        return self.store.selection(self._scan)

    def speech_selection(self) -> SelectionState:
        return self.store.selection(self._speech)

    def filtering_selection(self) -> SelectionState:
        return self.store.selection(self._filtering)

    def edit_basis_selection(self) -> SelectionState:
        return self.store.selection(self._edit_basis)

    def load_edit_basis(self) -> EditBasis | None:
        identity = self._identity(self._edit_basis, "edit-basis-1")
        if identity is None:
            return None

        def decode(directory: Path) -> EditBasis:
            basis = decode_edit_basis((directory / _PAYLOAD).read_bytes())
            if basis.content_id != self.content_id:
                raise StorageError("Stored edit basis belongs to another content item")
            return basis

        def validate(directory: Path) -> None:
            decode(directory)

        with self.store.open_current(
            self._edit_basis, identity, validate_domain=validate
        ) as path:
            return decode(path)

    def publish_edit_basis(
        self,
        basis: EditBasis,
        *,
        expected: SelectionState,
        is_current: Freshness,
    ) -> Selection:
        if basis.content_id != self.content_id or basis.edits is None:
            raise StorageError("Edit basis is incomplete or belongs to another item")
        raw = canonical_json(edit_basis_value(basis))
        generation = uuid4().hex

        def validate(directory: Path) -> None:
            decoded = decode_edit_basis((directory / _PAYLOAD).read_bytes())
            if decoded != basis:
                raise StorageError("Stored edit basis differs")

        return self._publish(
            self._edit_basis,
            generation,
            "edit-basis-1",
            raw,
            expected,
            is_current,
            validate,
        )

    def load_filtering(self, signature: FilteringSignature) -> FilteringResult | None:
        """Load historical evidence for a signature, not proof of source freshness."""
        identity = self._identity(self._filtering, signature.sha256)
        if identity is None:
            return None

        def decode(directory: Path) -> FilteringResult:
            result = decode_filtering((directory / _PAYLOAD).read_bytes())
            if result.content_id != self.content_id or result.signature != signature:
                raise StorageError("Stored filtering context or signature differs")
            return result

        def validate(directory: Path) -> None:
            decode(directory)

        with self.store.open_current(
            self._filtering,
            identity,
            validate_domain=validate,
        ) as path:
            return decode(path)

    def publish_filtering(
        self, job: JobSnapshot, *, expected: SelectionState, is_current: Freshness
    ) -> Selection:
        """Publish only a completed filtering job under caller freshness checks."""
        self._check_job(job)
        if (
            not isinstance(job.result, FilteringEvaluation)
            or job.result.result.content_id != self.content_id
        ):
            raise StorageError("Completed job has no matching filtering result")
        result = job.result.result
        raw = canonical_json(filtering_value(result))

        def validate(directory: Path) -> None:
            decoded = decode_filtering((directory / _PAYLOAD).read_bytes())
            if (
                decoded.content_id != self.content_id
                or decoded.signature != result.signature
            ):
                raise StorageError("Stored filtering context or signature differs")

        return self._publish(
            self._filtering,
            job.job_id,
            result.signature.sha256,
            raw,
            expected,
            is_current,
            validate,
        )

    def _check_context(self, scan: ScanResult) -> None:
        if (scan.source_id, scan.content_id) != (self.source_id, self.content_id):
            raise StorageError("Result belongs to another original context")

    def _check_job(self, job: JobSnapshot) -> None:
        if (
            job.state != JobState.COMPLETED
            or job.physical_running
            or job.plan.provider != self.provider
        ):
            raise StorageError("Only a completed job can publish its result")

    def _identity(self, key: str, configuration: str) -> ResultIdentity | None:
        identity = self.store.current_identity(key)
        if identity is None:
            return None
        if identity.source != self._source:
            raise StorageError("Stored result belongs to another original context")
        if identity.configuration != configuration:
            return None
        return identity

    def load_scan(self, configuration: str) -> ScanResult | None:
        """Read structurally valid historical evidence for the scan configuration."""
        identity = self._identity(self._scan, configuration)
        if identity is None:
            return None

        def decode(directory: Path) -> ScanResult:
            scan = decode_scan((directory / _PAYLOAD).read_bytes())
            self._check_context(scan)
            return scan

        def validate(directory: Path) -> None:
            decode(directory)

        with self.store.open_current(
            self._scan, identity, validate_domain=validate
        ) as path:
            return decode(path)

    def load_stamped_scan(
        self, configuration: str
    ) -> tuple[ScanResult, bytes | None] | None:
        """Read scan and optional stamp from one validated current bundle."""
        identity = self._identity(self._scan, configuration)
        if identity is None:
            return None

        def decode(directory: Path) -> tuple[ScanResult, bytes | None]:
            scan = decode_scan((directory / _PAYLOAD).read_bytes())
            self._check_context(scan)
            stamp_path = directory / _STAMP
            try:
                raw_stamp = stamp_path.read_bytes()
            except FileNotFoundError:
                return scan, None
            return scan, raw_stamp

        def validate(directory: Path) -> None:
            decode(directory)

        with self.store.open_current(
            self._scan, identity, validate_domain=validate
        ) as path:
            return decode(path)

    def load_speech(
        self, signature: AnalysisSignature, scan_configuration: str
    ) -> tuple[ScanResult, SpeechScanResult] | None:
        """Read historical speech only for the matching analysis signature."""
        configuration = canonical_json([scan_configuration, signature.sha256]).decode()
        identity = self._identity(self._speech, configuration)
        if identity is None:
            return None

        def decode(directory: Path) -> tuple[ScanResult, SpeechScanResult]:
            scan, speech = decode_speech((directory / _PAYLOAD).read_bytes())
            self._check_context(scan)
            if speech.signature != signature:
                raise StorageError("Stored analysis signature differs")
            return scan, speech

        def validate(directory: Path) -> None:
            decode(directory)

        with self.store.open_current(
            self._speech, identity, validate_domain=validate
        ) as path:
            return decode(path)

    def publish_scan(
        self,
        job: JobSnapshot,
        configuration: str,
        *,
        expected: SelectionState,
        is_current: Freshness,
        stamp: bytes | None = None,
    ) -> Selection:
        self._check_job(job)
        if not isinstance(job.result, ScanResult):
            raise StorageError("Completed job has no scan result")
        self._check_context(job.result)
        raw = canonical_json(scan_value(job.result))

        def validate(directory: Path) -> None:
            self._check_context(decode_scan((directory / _PAYLOAD).read_bytes()))
            stored_stamp = directory / _STAMP
            if stamp is None:
                if stored_stamp.exists():
                    raise StorageError("Unexpected game stamp")
            elif stored_stamp.read_bytes() != stamp:
                raise StorageError("Stored game stamp differs")

        return self._publish(
            self._scan,
            job.job_id,
            configuration,
            raw,
            expected,
            is_current,
            validate,
            extra_files={_STAMP: stamp} if stamp is not None else None,
        )

    def publish_speech(
        self,
        job: JobSnapshot,
        scan: ScanResult,
        signature: AnalysisSignature,
        scan_configuration: str,
        *,
        expected: SelectionState,
        is_current: Freshness,
    ) -> Selection:
        self._check_job(job)
        self._check_context(scan)
        if (
            not isinstance(job.result, SpeechScanResult)
            or job.result.signature != signature
        ):
            raise StorageError("Completed job has no matching speech result")
        raw = canonical_json(speech_value(scan, job.result))

        def validate(directory: Path) -> None:
            source, speech = decode_speech((directory / _PAYLOAD).read_bytes())
            self._check_context(source)
            if speech.signature != signature:
                raise StorageError("Stored analysis signature differs")

        return self._publish(
            self._speech,
            job.job_id,
            canonical_json([scan_configuration, signature.sha256]).decode(),
            raw,
            expected,
            is_current,
            validate,
        )

    def _publish(
        self,
        key: str,
        job_id: str,
        configuration: str,
        raw: bytes,
        expected: SelectionState,
        is_current: Freshness,
        validate: Callable[[Path], None],
        extra_files: dict[str, bytes] | None = None,
    ) -> Selection:
        _require_current(is_current)
        identity = ResultIdentity(self._source, configuration, job_id)
        with self.store.stage(job_id, minimum_bytes=len(raw)) as area:
            (area.path / _PAYLOAD).write_bytes(raw)
            for name, content in (extra_files or {}).items():
                (area.path / name).write_bytes(content)
            return self.store.publish(
                area,
                key,
                identity,
                expected=expected,
                is_current=is_current,
                validate_domain=validate,
            )
