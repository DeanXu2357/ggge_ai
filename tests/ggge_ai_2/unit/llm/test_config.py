from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.llm.claude import ClaudeLlm
from ggge_ai_2.llm.config import load_llm, load_model
from ggge_ai_2.llm.contract import LlmCaller
from ggge_ai_2.llm.fallback import FallbackLlm
from ggge_ai_2.llm.llama_swap import LlamaSwapLlm
from ggge_ai_2.llm.ollama import OllamaLlm

REPO_CONFIG = Path(__file__).resolve().parents[4] / "config" / "llm.yaml"
MODELS = """
models:
  haiku:
    provider: anthropic
    model: claude-haiku-5-5
    timeout_s: 30
  local:
    provider: llama_swap
    base_url: http://gpu:9292
    model: gemma4-26b
    timeout_s: 120
  old:
    provider: ollama
    base_url: http://gpu:11434
    model: gemma4:31b
    timeout_s: 45
    num_ctx: 4096
  strange:
    provider: other
"""
LOCAL = LlamaSwapLlm("http://gpu:9292", "gemma4-26b", 120.0)
OLD = OllamaLlm("http://gpu:11434", "gemma4:31b", 45.0, 4096)


def config(tmp_path: Path, use: str) -> Path:
    path = tmp_path / "llm.yaml"
    path.write_text(f"use:\n  text_reader: {use}\n{MODELS}", encoding="utf-8")
    return path


def test_one_name_gives_the_model_itself(tmp_path: Path) -> None:
    assert load_llm(config(tmp_path, "[local]"), LlmCaller.TEXT_READER) == LOCAL


def test_the_order_of_the_names_is_the_order_of_the_fallback(tmp_path: Path) -> None:
    llm = load_llm(config(tmp_path, "[old, local]"), LlmCaller.TEXT_READER)

    assert llm == FallbackLlm((OLD, LOCAL))


def test_a_claude_model_gets_its_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    llm = load_model(config(tmp_path, "[haiku]"), "haiku")

    assert isinstance(llm, ClaudeLlm)
    assert (llm.model, llm.client.timeout) == ("claude-haiku-5-5", 30.0)


@pytest.mark.parametrize(
    ("use", "message"),
    [
        ("[missing]", "unknown llm model: missing"),
        ("[strange]", "unknown llm provider: other"),
        ("[]", "no llm model for text_reader"),
    ],
)
def test_a_wrong_config_fails(tmp_path: Path, use: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_llm(config(tmp_path, use), LlmCaller.TEXT_READER)


@pytest.mark.parametrize("caller", list(LlmCaller))
def test_the_config_of_the_repo_loads(caller: LlmCaller, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    load_llm(REPO_CONFIG, caller)
