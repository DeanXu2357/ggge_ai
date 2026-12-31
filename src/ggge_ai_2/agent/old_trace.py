"""Bring the plan trace of an older run to the present form of 'trace_json'.

Only the tools that read a run log again use this module. Each function adds the fields that the
older run did not log, and changes no other field.
"""

from __future__ import annotations

from ggge_ai_2.agent.trace_json import Json


def upgrade_record(data: Json) -> Json:
    added: Json = {"covered_cells": [], "max_covered_cells": []}
    return added | data


def upgrade_belief(data: Json) -> Json:
    added: Json = {"seen": []}
    return added | data
