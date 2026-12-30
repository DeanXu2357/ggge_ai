from __future__ import annotations

import logging
from dataclasses import dataclass

from ggge_ai_2.llm.contract import Llm, LlmAnswer, LlmError, LlmRequest

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FallbackLlm:
    """Asks the models in their order until one gives a whole answer."""

    llms: tuple[Llm, ...]

    def ask(self, request: LlmRequest) -> LlmAnswer:
        *others, last = self.llms
        for llm in others:
            try:
                return llm.ask(request)
            except LlmError as error:
                log.warning("llm failed", extra={"caller": request.caller, "error": str(error)})
        return last.ask(request)

    def check(self) -> None:
        """Check only the first model. A run can start while a fallback is down."""
        self.llms[0].check()
