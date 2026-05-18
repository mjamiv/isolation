"""Tool registry for the IsoVis MCP server."""

from __future__ import annotations

from typing import Any

from mcp.types import TextContent, Tool

from mcp_server.tools._base import ToolDefinition


class ToolRegistry:
    """Central registry for MCP tool definitions and category instructions."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._instructions: dict[str, str] = {}

    def register(self, defn: ToolDefinition) -> None:
        name = defn.tool.name
        if name in self._tools:
            raise ValueError(f"Duplicate tool name: {name}")
        self._tools[name] = defn

    def register_instructions(self, category: str, text: str) -> None:
        self._instructions[category] = text

    def list_tools(self) -> list[Tool]:
        tools = [defn.tool for defn in self._tools.values()]
        tools.insert(
            0,
            Tool(
                name="get_isovis_tool_instructions",
                description=(
                    "Get usage instructions for IsoVis seismic isolation tools. "
                    "Call this first to understand model format, units, analysis "
                    "selection, result interpretation, and engineering caveats."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "tool_name": {
                            "type": "string",
                            "description": (
                                "Instruction category to return "
                                f"(available: {', '.join(sorted(self._instructions))})"
                            ),
                        }
                    },
                },
            ),
        )
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> list[TextContent]:
        if name == "get_isovis_tool_instructions":
            return await self._handle_instructions(arguments)

        defn = self._tools.get(name)
        if defn is None:
            raise ValueError(f"Unknown tool: {name}")
        return await defn.handler(arguments)

    async def _handle_instructions(self, arguments: dict[str, Any]) -> list[TextContent]:
        tool_name = arguments.get("tool_name", "")
        if tool_name and tool_name in self._instructions:
            return [TextContent(type="text", text=self._instructions[tool_name])]
        if tool_name:
            available = ", ".join(sorted(self._instructions))
            return [
                TextContent(
                    type="text",
                    text=f"No instructions found for '{tool_name}'. Available: {available}",
                )
            ]

        all_text = "\n\n".join(self._instructions.values())
        return [TextContent(type="text", text=all_text)]
