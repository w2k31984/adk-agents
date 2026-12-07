"""Support ticket creation tool."""

import uuid
from typing import Any
from dotenv import load_dotenv
from google.adk.tools import ToolContext

load_dotenv()

from ..services.tickets.manager import TicketManager

ticket_manager = TicketManager()


def create_ticket(
    subject: str,
    description: str,
    tool_context: ToolContext,
    priority: str = "media",
    category: str = "general",
) -> dict[str, Any]:
    """Creates a support ticket in the system.

    Args:
        subject: Short title of the issue.
        description: Detailed description of the issue.
        priority: Priority level (baja=low, media=medium, alta=high).
        category: The category of the ticket ('technical' or 'billing').

    Returns:
        Dict with the created ticket ID, status, and a message for the agent
        to relay to the user (success URL or error reason).
    """
    ticket_id = str(uuid.uuid4())[:8]
    result = ticket_manager.create_ticket(
        ticket_id, subject, description, priority, category
    )

    ticket_data = {
        "ticket_id": ticket_id,
        "subject": subject,
        "priority": priority,
        "category": category,
        "status": "created" if result.get("success") else "error",
        "message": result.get("message", "Unknown error"),
    }

    if result.get("success"):
        tool_context.state["latest_ticket"] = ticket_data
        created_tickets = tool_context.state.get("created_tickets", [])
        created_tickets.append(ticket_data)
        tool_context.state["created_tickets"] = created_tickets

    return ticket_data