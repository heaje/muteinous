"""Model-independent bridge from managed model storage to the judge contract."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from muteinous.core.filtering.judgment import (
    ContextJudge,
    JudgeIdentity,
    JudgeProvider,
    JudgeRequest,
    JudgeSetupBlocker,
    JudgeUnavailability,
)

from .manifest import ModelManifest
from .models import (
    ModelCorrupt,
    ModelMissing,
    ModelNotSupported,
    ModelStore,
    ResolvedModel,
)


@dataclass(frozen=True, slots=True)
class JudgeAdapter:
    manifest: ModelManifest
    identity: JudgeIdentity
    load: Callable[[ResolvedModel], ContextJudge]


@dataclass(slots=True)
class ManagedJudgeProvider(JudgeProvider):
    store: ModelStore
    adapter: JudgeAdapter
    identity: JudgeIdentity = field(init=False)
    _judge: ContextJudge | None = field(default=None, init=False, repr=False)
    _load_lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )

    def __post_init__(self) -> None:
        self.identity = self.adapter.identity

    def require_judge(self) -> ContextJudge:
        self._resolve_active()
        return self

    def _resolve_active(self) -> ResolvedModel:
        try:
            return self.store.resolve_active(self.adapter.manifest)
        except ModelMissing as exc:
            raise JudgeSetupBlocker(JudgeUnavailability.MISSING, str(exc)) from exc
        except ModelCorrupt as exc:
            raise JudgeSetupBlocker(JudgeUnavailability.CORRUPT, str(exc)) from exc
        except ModelNotSupported as exc:
            raise JudgeSetupBlocker(JudgeUnavailability.INCOMPATIBLE, str(exc)) from exc

    def judge(self, request: JudgeRequest, cancelled: Callable[[], bool]) -> float:
        with self._load_lock:
            if self._judge is None:
                resolved = self._resolve_active()
                try:
                    self._judge = self.adapter.load(resolved)
                except MemoryError:
                    raise
                except Exception as exc:
                    raise JudgeSetupBlocker(
                        JudgeUnavailability.INCOMPATIBLE,
                        f"Could not load judge ({type(exc).__name__})",
                    ) from exc
            return self._judge.judge(request, cancelled)

    def release(self) -> None:
        """Release judge memory; callers must keep judging out of speech analysis."""
        with self._load_lock:
            self._judge = None
