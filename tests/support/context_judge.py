"""Small controllable context-judge fake for contract tests."""

from collections.abc import Callable
from typing import TypeAlias

from muteinous.core.filtering.judgment import (
    ContextJudge,
    JudgeIdentity,
    JudgeRequest,
    JudgeSetupBlocker,
    JudgeUnavailability,
)

Answer: TypeAlias = float | Callable[[JudgeRequest], float]


class FakeJudge:
    def __init__(
        self,
        answer: Answer | tuple[Answer, ...] = 0.9,
        identity: JudgeIdentity | None = None,
    ) -> None:
        self.identity = identity or JudgeIdentity(
            "fake", "1", "fake-prompt", "1", "probability", 0.5, 0.7
        )
        self.answer = answer
        self.requests: list[JudgeRequest] = []

    def judge(self, request: JudgeRequest, cancelled: Callable[[], bool]) -> float:
        self.requests.append(request)
        answer = (
            self.answer[len(self.requests) - 1]
            if isinstance(self.answer, tuple)
            else self.answer
        )
        return answer(request) if callable(answer) else answer


class FakeJudgeProvider:
    def __init__(
        self,
        judge: ContextJudge,
        reason: JudgeUnavailability | None = None,
    ) -> None:
        self.judge = judge
        self.reason = reason
        self.required = False

    def require_judge(self) -> ContextJudge:
        self.required = True
        if self.reason is not None:
            raise JudgeSetupBlocker(self.reason)
        return self.judge
