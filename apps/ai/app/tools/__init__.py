"""
The tools the model can call, grouped by domain. Each one wraps ERP API endpoints.

    registry.py  @tool decorator, Tool, ToolContext (start here to add a tool)
    erp.py       the HTTP client for the ERP API
    catalog.py   search, get_client, get_product_stock, find_alternatives, get_price
    context.py   search_context, get_context, save_context
    history.py   get_client_history, log_client_event, get_supplier_history, log_supplier_event
    orders.py    create_draft_order, add_order_line, confirm_order, get_order
    calls.py     resolve_call, record_supplier_answer, call_outcome (outbound calls only, see call_tools)
    intake.py    identify_caller, order_add, order_change, order_confirm, stock_price, hand_over (inbound order calls only)

A new file needs one more line: import it below so its @tool functions get registered.
"""

from . import calls, catalog, context, history, intake, orders  # noqa: F401  (importing registers the tools)
from .calls import CALL_TOOL_NAMES, call_tools
from .intake import INTAKE_TOOL_NAMES, intake_tools
from .erp import ErpClient
from .registry import TOOLS, Tool, ToolContext, tool


def all_tools() -> list[Tool]:
    """The general tools (chat, inbound voice, commands). The outbound-call tools only exist during a call: call_tools()."""
    return [t for t in TOOLS.values() if t.name not in CALL_TOOL_NAMES and t.name not in INTAKE_TOOL_NAMES]


__all__ = ["TOOLS", "ErpClient", "Tool", "ToolContext", "all_tools", "call_tools", "intake_tools", "tool"]
