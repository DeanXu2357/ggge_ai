from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol


class LlmCaller(StrEnum):
    INTERPRETER = "interpreter"
    TEXT_READER = "text_reader"


class LlmError(Exception):
    pass


class LlmUnavailable(LlmError):
    """The model did not get the request, or its server gave no usable reply."""


class LlmIncomplete(LlmError):
    """The model refused the request, or its answer has no end."""


@dataclass(frozen=True)
class LlmImage:
    media_type: Literal["image/png", "image/jpeg"]
    data: bytes


@dataclass(frozen=True)
class LlmRequest:
    caller: LlmCaller
    prompt: str
    # The JSON schema of the answer.
    schema: Mapping[str, object]
    # The limit of the answer. The thinking of a model does not count.
    max_tokens: int
    system: str = ""
    image: LlmImage | None = None


@dataclass(frozen=True)
class LlmAnswer:
    text: str
    model: str
    # The input tokens that did not come from the cache.
    input_tokens: int | None
    cached_tokens: int | None
    output_tokens: int | None


class Llm(Protocol):
    def ask(self, request: LlmRequest) -> LlmAnswer:
        """Return the whole answer of the model.

        Raise 'LlmUnavailable' or 'LlmIncomplete' when there is none. The text can still break
        the schema, so the caller validates it.
        """
        ...

    def check(self) -> None:
        """Raise 'LlmUnavailable' when the setup of the model is not ready.

        Do not send a request to the model, because that can cost money or load the model.
        """
        ...
