#!/usr/bin/env python3
"""IsoVis MCP server using stdio transport."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from mcp_server.errors import CalculationError, ValidationError
from mcp_server.tools import create_registry

server = Server("isovis")
registry = create_registry()


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List available MCP tools."""
    return registry.list_tools()


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    """Dispatch MCP tool calls through the registry."""
    try:
        return await registry.call_tool(name, arguments)
    except ValidationError as exc:
        return [TextContent(type="text", text=json.dumps({"error": str(exc)}, indent=2))]
    except CalculationError as exc:
        return [TextContent(type="text", text=json.dumps({"error": str(exc)}, indent=2))]
    except ValueError as exc:
        return [TextContent(type="text", text=json.dumps({"error": str(exc)}, indent=2))]
    except Exception:
        return [
            TextContent(
                type="text",
                text=json.dumps({"error": "IsoVis MCP tool failed internally"}, indent=2),
            )
        ]


async def main() -> None:
    """Run the stdio MCP server."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
