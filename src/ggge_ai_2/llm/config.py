from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import anthropic
import yaml

from ggge_ai_2.llm.claude import ClaudeLlm
from ggge_ai_2.llm.contract import Llm, LlmCaller
from ggge_ai_2.llm.fallback import FallbackLlm
from ggge_ai_2.llm.llama_swap import LlamaSwapLlm
from ggge_ai_2.llm.ollama import OllamaLlm


def load_llm(path: Path, caller: LlmCaller) -> Llm:
    """Return the model of the caller. More than one name gives a fallback in their order."""
    raw = _read(path)
    names = raw["use"][caller.value]
    if not names:
        raise ValueError(f"no llm model for {caller.value}")
    llms = tuple(_model(raw, str(name)) for name in names)
    return llms[0] if len(llms) == 1 else FallbackLlm(llms)


def load_model(path: Path, name: str) -> Llm:
    return _model(_read(path), name)


def _read(path: Path) -> Mapping[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _model(raw: Mapping[str, Any], name: str) -> Llm:
    values = raw["models"].get(name)
    if values is None:
        raise ValueError(f"unknown llm model: {name}")
    match values["provider"]:
        case "anthropic":
            client = anthropic.Anthropic(timeout=float(values["timeout_s"]))
            return ClaudeLlm(client, str(values["model"]))
        case "llama_swap":
            return LlamaSwapLlm(
                str(values["base_url"]),
                str(values["model"]),
                float(values["timeout_s"]),
            )
        case "ollama":
            return OllamaLlm(
                str(values["base_url"]),
                str(values["model"]),
                float(values["timeout_s"]),
                int(values["num_ctx"]),
            )
        case provider:
            raise ValueError(f"unknown llm provider: {provider}")
