"""Registry tests for the IsoVis MCP server."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "mcp_server" / "tools"
SKIP_MODULES = {"_base.py", "__init__.py"}


def _tool_module_stems() -> list[str]:
    return sorted(
        path.stem
        for path in TOOLS_DIR.glob("*.py")
        if path.name not in SKIP_MODULES
    )


@pytest.fixture()
def registry():
    from mcp_server.tools import create_registry

    return create_registry()


def test_registry_has_tools(registry) -> None:
    assert registry.list_tools()


def test_tools_have_required_fields(registry) -> None:
    for tool in registry.list_tools():
        assert tool.name
        assert tool.description
        assert tool.inputSchema


def test_instructions_meta_tool_present(registry) -> None:
    names = [tool.name for tool in registry.list_tools()]
    assert "get_isovis_tool_instructions" in names


@pytest.mark.parametrize("module_stem", _tool_module_stems())
def test_tool_module_has_register(module_stem: str) -> None:
    mod = importlib.import_module(f"mcp_server.tools.{module_stem}")
    assert hasattr(mod, "register")
    assert callable(mod.register)


def test_all_tool_modules_wired_in_init() -> None:
    init_source = (TOOLS_DIR / "__init__.py").read_text()
    for stem in _tool_module_stems():
        mod = importlib.import_module(f"mcp_server.tools.{stem}")
        if hasattr(mod, "register") and callable(mod.register):
            assert f"from mcp_server.tools import {stem}" in init_source
