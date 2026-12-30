from __future__ import annotations

from dataclasses import dataclass, field

from ggge_ai_2.llm.contract import LlmAnswer, LlmError, LlmRequest


@dataclass
class FakeLlm:
    """Gives one text for each request, or raises the error."""

    text: str = ""
    error: LlmError | None = None
    model: str = "fake"
    requests: list[LlmRequest] = field(default_factory=lambda: [])
    checks: int = 0

    def ask(self, request: LlmRequest) -> LlmAnswer:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return LlmAnswer(self.text, self.model, 100, 2000, 20)

    def check(self) -> None:
        self.checks += 1
        if self.error is not None:
            raise self.error
