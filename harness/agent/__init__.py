"""Starter implementations for the shared ReAct loop and its two agents.

Part 1 completes the generic loop (``base.py``) and the coding-agent tool
executor (``code_agent.py``). Part 2 adds context compaction to that loop. Part
3 reuses it and implements one new domain tool, ``play_move``
(``chess_agent.py``).
"""

from harness.agent.base import (
    MAX_OBSERVATION_CHARS,
    Agent,
    StepLimitError,
    format_tool_output,
    rough_message_tokens,
)
from harness.agent.code_agent import CodeAgent

__all__ = [
    "MAX_OBSERVATION_CHARS",
    "Agent",
    "CodeAgent",
    "StepLimitError",
    "format_tool_output",
    "rough_message_tokens",
]
