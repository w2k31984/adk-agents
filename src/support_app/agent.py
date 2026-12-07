"""ADK entrypoint: exposes root_agent for `adk web src`."""

from .agents.root_agent import root_agent

__all__ = ["root_agent"]
