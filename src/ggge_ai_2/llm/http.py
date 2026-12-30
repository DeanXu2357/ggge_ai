from __future__ import annotations


import json
import urllib.error
import urllib.request
from collections.abc import Callable
from http.client import HTTPException

from pydantic import BaseModel, ValidationError

from ggge_ai_2.llm.contract import LlmUnavailable

# Sends the body, or a GET request without one, and returns the body of the reply.
Http = Callable[[str, bytes | None, float], bytes]


def send(url: str, body: bytes | None, timeout: float) -> bytes:
    request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def exchange[Reply: BaseModel](
    http: Http, url: str, body: object | None, timeout: float, form: type[Reply]
) -> Reply:
    """Return the reply in its form. Raise 'LlmUnavailable' when there is none."""
    raw = None if body is None else json.dumps(body).encode()
    try:
        return form.model_validate_json(http(url, raw, timeout))
    except urllib.error.HTTPError as error:
        detail = error.read(500).decode(errors="replace")
        raise LlmUnavailable(f"{url}: {error}: {detail}") from error
    except (OSError, HTTPException, ValidationError) as error:
        raise LlmUnavailable(f"{url}: {error}") from error
