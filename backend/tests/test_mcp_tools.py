"""Tool-handler tests for IsoVis MCP tools."""

from __future__ import annotations

import json

import pytest


def _payload(response):
    return json.loads(response[0].text)


@pytest.mark.asyncio
async def test_validate_isovis_model_accepts_backend_shape(minimal_2d_model):
    from mcp_server.tools import create_registry

    registry = create_registry()
    response = await registry.call_tool("validate_isovis_model", {"model": minimal_2d_model})
    payload = _payload(response)

    assert payload["status"] == "OK"
    assert payload["model"]["nodes"] == 2
    assert payload["model"]["elements"] == 1


@pytest.mark.asyncio
async def test_validate_isovis_model_accepts_frontend_shape(minimal_2d_model):
    from mcp_server.tools import create_registry

    frontend_model = {
        "modelInfo": minimal_2d_model["model_info"],
        "nodes": minimal_2d_model["nodes"],
        "materials": minimal_2d_model["materials"],
        "sections": [
            {**section, "materialId": section["material_id"]}
            for section in minimal_2d_model["sections"]
        ],
        "elements": [
            {
                "id": 1,
                "type": "beam",
                "nodeI": 1,
                "nodeJ": 2,
                "sectionId": 1,
                "transform": "Linear",
            }
        ],
        "loads": [{"type": "nodeLoad", "nodeId": 2, "fx": 0, "fy": -10, "mz": 0}],
    }

    registry = create_registry()
    response = await registry.call_tool("validate_isovis_model", {"model": frontend_model})
    payload = _payload(response)

    assert payload["status"] == "OK"
    assert payload["model"]["elements"] == 1
    assert payload["model"]["loads"] == 1


@pytest.mark.asyncio
async def test_run_modal_analysis_uses_solver_summary(monkeypatch, minimal_2d_model):
    from mcp_server.tools import create_registry, isovis_analysis

    def fake_modal(model, num_modes):
        assert num_modes == 2
        return {"periods": [1.25, 0.42], "frequencies": [0.8, 2.38]}

    monkeypatch.setattr(isovis_analysis, "_run_modal_solver", fake_modal)

    registry = create_registry()
    response = await registry.call_tool(
        "run_modal_analysis",
        {"model": minimal_2d_model, "num_modes": 2, "orchestrator_run_id": "run-123"},
    )
    payload = _payload(response)

    assert payload["status"] == "OK"
    assert payload["orchestrator_run_id"] == "run-123"
    assert payload["summary"]["num_modes"] == 2
    assert payload["summary"]["fundamental_period"] == 1.25


@pytest.mark.asyncio
async def test_run_static_analysis_omits_raw_by_default(monkeypatch, minimal_2d_model):
    from mcp_server.tools import create_registry, isovis_analysis

    def fake_static(model):
        return {
            "node_displacements": {"2": [0.1, -0.2, 0.0]},
            "reactions": {"1": [0.0, 10.0, 100.0]},
        }

    monkeypatch.setattr(isovis_analysis, "_run_static_solver", fake_static)

    registry = create_registry()
    response = await registry.call_tool("run_static_analysis", {"model": minimal_2d_model})
    payload = _payload(response)

    assert payload["status"] == "OK"
    assert payload["summary"]["max_displacement_node"] == "2"
    assert "raw_results" not in payload
