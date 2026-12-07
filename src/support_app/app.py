"""Application entrypoint for the Support Multi-Agent system."""

from google.adk.apps import App
from google.adk.memory import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

from .agents.root_agent import root_agent

memory_service = InMemoryMemoryService()
session_service = InMemorySessionService()

app = App(
    name="support_app",
    root_agent=root_agent,
)

runner = Runner(
    app=app,
    session_service=session_service,
    memory_service=memory_service,
)