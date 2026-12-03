import logging
from typing import Literal
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from app.services import ticket_service

logger = logging.getLogger(__name__)


class CreateTicketInput(BaseModel):
    """Structured input schema for autonomous IT support ticket creation."""

    issue: str = Field(
        description="Short summary of the employee's unresolved IT problem (3-300 characters)."
    )
    category: Literal["Network", "Hardware", "Software", "Account", "Other"] = Field(
        description="Ticket category: Network, Hardware, Software, Account, or Other."
    )
    priority: Literal["Low", "Medium", "High"] = Field(
        description=(
            "Ticket priority based on business impact: "
            "High (critical access/work blocked), "
            "Medium (normal work impacted with workaround), "
            "Low (minor/non-urgent)."
        )
    )
    description: str = Field(
        description="Detailed problem description, including symptoms and troubleshooting steps already attempted."
    )


def _safe_category(category: str) -> str:
    try:
        return ticket_service.normalize_category(category)
    except ValueError:
        return "Other"


def _safe_priority(priority: str) -> str:
    try:
        return ticket_service.normalize_priority(priority)
    except ValueError:
        return "Medium"


@tool("create_ticket", args_schema=CreateTicketInput)
def create_ticket(issue: str, category: str, priority: str, description: str) -> dict:
    """Create an IT support ticket in SQLite when troubleshooting fails, human IT support is needed, or escalation is requested."""
    try:
        ticket = ticket_service.create_ticket(
            issue=issue,
            category=_safe_category(category),
            priority=_safe_priority(priority),
            description=description,
            status="Open",
            created_by="AI Agent",
        )
        logger.info("Created IT support ticket %s (%s/%s)", ticket["ticket_id"], ticket["category"], ticket["priority"])
        return {"success": True, "ticket": ticket}
    except Exception as exc:
        logger.exception("Failed to create IT support ticket: %s", exc)
        return {"success": False, "error": str(exc)}
