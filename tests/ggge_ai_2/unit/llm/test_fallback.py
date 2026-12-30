from __future__ import annotations

import logging

import pytest

from ggge_ai_2.llm.contract import LlmCaller, LlmError, LlmIncomplete, LlmRequest, LlmUnavailable
from ggge_ai_2.llm.fallback import FallbackLlm
from tests.ggge_ai_2.fakes.llm import FakeLlm

REQUEST = LlmRequest(LlmCaller.TEXT_READER, "read it", {}, 400)


def test_the_first_model_answers_and_the_next_gets_no_request() -> None:
    first, second = FakeLlm("one"), FakeLlm("two")

    assert FallbackLlm((first, second)).ask(REQUEST).text == "one"
    assert not second.requests


@pytest.mark.parametrize("error", [LlmUnavailable("down"), LlmIncomplete("cut")])
def test_the_next_model_gets_the_same_request_after_an_error(
    error: LlmError, caplog: pytest.LogCaptureFixture
) -> None:
    first, second = FakeLlm(error=error), FakeLlm("two")

    with caplog.at_level(logging.WARNING):
        assert FallbackLlm((first, second)).ask(REQUEST).text == "two"

    assert first.requests == second.requests == [REQUEST]
    assert [record.getMessage() for record in caplog.records] == ["llm failed"]


def test_each_request_starts_at_the_first_model() -> None:
    first, second = FakeLlm(error=LlmUnavailable("down")), FakeLlm("two")
    chain = FallbackLlm((first, second))
    chain.ask(REQUEST)
    first.error, first.text = None, "one"

    assert chain.ask(REQUEST).text == "one"


def test_the_last_error_comes_out_when_no_model_answers() -> None:
    chain = FallbackLlm(
        (FakeLlm(error=LlmIncomplete("cut")), FakeLlm(error=LlmUnavailable("down")))
    )

    with pytest.raises(LlmUnavailable, match="down"):
        chain.ask(REQUEST)


def test_the_check_covers_only_the_first_model() -> None:
    ready, down = FakeLlm(), FakeLlm(error=LlmUnavailable("down"))

    FallbackLlm((ready, down)).check()
    with pytest.raises(LlmUnavailable, match="down"):
        FallbackLlm((down, ready)).check()

    assert (ready.checks, down.checks) == (1, 1)
