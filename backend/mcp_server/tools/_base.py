"""Base types for MCP tool definitions."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from mcp.types import TextContent, Tool

ToolHandler = Callable[[dict[str, Any]], Awaitable[list[TextContent]]]


@dataclass(frozen=True)
class ToolDefinition:
    """Pairs an MCP Tool schema with its async handler."""

    tool: Tool
    handler: ToolHandler
