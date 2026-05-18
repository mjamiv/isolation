"""Tool modules for the IsoVis MCP server."""

from mcp_server.registry import ToolRegistry


def create_registry() -> ToolRegistry:
    """Create and populate the MCP tool registry."""
    registry = ToolRegistry()

    from mcp_server.tools import isovis_analysis

    isovis_analysis.register(registry)

    return registry
