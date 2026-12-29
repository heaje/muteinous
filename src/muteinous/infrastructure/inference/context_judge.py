"""Model-independent bridge from managed model storage to the judge contract."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from muteinous.core.filtering.judgment import (
    ContextJudge,
    JudgeProvider,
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
    load: Callable[[ResolvedModel], ContextJudge]


@dataclass(slots=True)
class ManagedJudgeProvider(JudgeProvider):
    store: ModelStore
    adapter: JudgeAdapter
    _judge: ContextJudge | None = field(default=None, init=False, repr=False)
    _load_lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )

    def require_judge(self) -> ContextJudge:
        try:
            resolved = self.store.resolve_active(self.adapter.manifest)
        except ModelMissing as exc:
            raise JudgeSetupBlocker(JudgeUnavailability.MISSING, str(exc)) from exc
        except ModelCorrupt as exc:
            raise JudgeSetupBlocker(JudgeUnavailability.CORRUPT, str(exc)) from exc
        except ModelNotSupported as exc:
            raise JudgeSetupBlocker(JudgeUnavailability.INCOMPATIBLE, str(exc)) from exc
        with self._load_lock:
            if self._judge is None:
                try:
                    self._judge = self.adapter.load(resolved)
                except MemoryError:
                    raise
                except Exception as exc:
                    raise JudgeSetupBlocker(
                        JudgeUnavailability.INCOMPATIBLE,
                        f"Could not load judge ({type(exc).__name__})",
                    ) from exc
            return self._judge
