"""IsoVis structural analysis MCP tools."""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any, Literal

from mcp.types import TextContent, Tool
from pydantic import ValidationError as PydanticValidationError

from app.core.config import settings
from app.routers.results import (
    _summarise_modal,
    _summarise_pushover,
    _summarise_static,
    _summarise_time_history,
)
from app.schemas.model import AnalysisParamsSchema, StructuralModelSchema
from mcp_server.errors import CalculationError, ValidationError
from mcp_server.registry import ToolRegistry
from mcp_server.tools._base import ToolDefinition

INSTRUCTIONS = """\
## IsoVis Analysis Tools

Use these tools for Triple Friction Pendulum and structural analysis workflows.

### Units and model format
- Models must match the IsoVis structural model schema.
- Backend snake_case and frontend camelCase model JSON are both accepted.
- Supported unit strings include `kip-in`, `kip-ft`, `kN-m`, `kN-mm`, `N-m`, `N-mm`,
  `lb-in`, and `lb-ft`.
- Element endpoints may be provided as `nodes: [i, j]` or frontend `nodeI`/`nodeJ`.
- Loads should be nodal loads. Frontend `{fx, fy, fz, mx, my, mz}` loads are converted
  to solver `values`.

### Tool selection
- Use `validate_isovis_model` first for unfamiliar model JSON.
- Use `run_modal_analysis` to check periods/frequencies and mass participation assumptions.
- Use `run_static_analysis` for gravity or user-applied nodal load response.
- Use `run_pushover_analysis` for capacity curve and hinge-state exploration.
- Use `run_time_history_analysis` for ground-motion response.
- Use `run_isolated_vs_fixed_comparison` for isolated-vs-fixed pushover or time-history
  comparisons.

### Result interpretation
- Outputs are compact JSON by default. Set `include_raw: true` only when the orchestrator
  needs full displacement/force histories.
- Treat warnings as engineering caveats, not cosmetic messages.
- These tools run numerical analyses; they do not replace sealed design review,
  site-specific hazard checks, constructibility review, or model QA.
"""

AnalysisType = Literal["static", "modal", "pushover", "time_history"]


def _json_response(payload: dict[str, Any]) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, indent=2, sort_keys=True))]


def _snake_key(key: str) -> str:
    key = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", key)
    key = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    return key.lower()


def _keys_to_snake(value: Any) -> Any:
    if isinstance(value, list):
        return [_keys_to_snake(item) for item in value]
    if isinstance(value, dict):
        return {_snake_key(str(key)): _keys_to_snake(item) for key, item in value.items()}
    return value


def _normalise_model_payload(model: Any) -> dict[str, Any]:
    if not isinstance(model, dict):
        raise ValidationError("model is required and must be an object")

    data = _keys_to_snake(model)
    info = data.setdefault("model_info", {})
    ndf = int(info.get("ndf", 3) or 3)

    for elem in data.get("elements", []):
        if "nodes" not in elem and "node_i" in elem and "node_j" in elem:
            elem["nodes"] = [elem["node_i"], elem["node_j"]]
        if elem.get("type") in {"beam", "column", "girder"}:
            elem["type"] = "elasticBeamColumn"

    for load in data.get("loads", []):
        load_type = str(load.get("type", "")).lower()
        if load_type in {"nodeload", "node_load", "node-load"}:
            load["type"] = "nodal"
        if "values" not in load:
            fx = float(load.get("fx", 0.0) or 0.0)
            fy = float(load.get("fy", 0.0) or 0.0)
            fz = float(load.get("fz", 0.0) or 0.0)
            mx = float(load.get("mx", 0.0) or 0.0)
            my = float(load.get("my", 0.0) or 0.0)
            mz = float(load.get("mz", 0.0) or 0.0)
            load["values"] = [fx, fy, fz, mx, my, mz] if ndf >= 6 else [fx, fy, mz]

    try:
        return StructuralModelSchema.model_validate(data).model_dump()
    except PydanticValidationError as exc:
        raise ValidationError(_format_pydantic_error(exc)) from exc


def _normalise_params_payload(params: dict[str, Any]) -> AnalysisParamsSchema:
    try:
        return AnalysisParamsSchema.model_validate(_keys_to_snake(params))
    except PydanticValidationError as exc:
        raise ValidationError(_format_pydantic_error(exc)) from exc


def _format_pydantic_error(exc: PydanticValidationError) -> str:
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(part) for part in first.get("loc", []))
    msg = first.get("msg", str(exc))
    return f"{loc}: {msg}" if loc else str(msg)


def _model_inventory(model: dict[str, Any]) -> dict[str, Any]:
    info = model.get("model_info", {})
    return {
        "name": info.get("name", "Untitled"),
        "units": info.get("units", "kN-m"),
        "ndm": info.get("ndm", 2),
        "ndf": info.get("ndf", 3),
        "z_up": bool(info.get("z_up", False)),
        "nodes": len(model.get("nodes", [])),
        "elements": len(model.get("elements", [])),
        "bearings": len(model.get("bearings", [])),
        "loads": len(model.get("loads", [])),
        "diaphragms": len(model.get("diaphragms", [])),
        "equal_dof_constraints": len(model.get("equal_dof_constraints", [])),
    }


def _warnings(model: dict[str, Any], analysis_type: AnalysisType | None = None) -> list[str]:
    warnings: list[str] = []
    info = model.get("model_info", {})
    if not model.get("nodes"):
        warnings.append("Model has no nodes; solver analyses will fail.")
    if not model.get("elements") and not model.get("bearings"):
        warnings.append("Model has no structural elements or bearings.")
    if analysis_type in {"static", "pushover"} and not model.get("loads"):
        warnings.append("Static and pushover analyses need applied loads for meaningful demand.")
    if analysis_type == "modal" and not model.get("loads") and not model.get("bearings"):
        warnings.append("Modal mass is inferred from gravity loads or bearings; none were found.")
    if info.get("ndm") == 3 and model.get("bearings") and not info.get("z_up"):
        warnings.append("3D bearing model will be treated as Z-up by the solver.")
    warnings.append(
        "Numerical result only; verify modeling assumptions, hazard inputs, and constructibility."
    )
    return warnings


def _base_response(
    *,
    kind: str,
    model: dict[str, Any],
    arguments: dict[str, Any],
    started_at: float,
) -> dict[str, Any]:
    return {
        "status": "OK",
        "kind": kind,
        "job_id": str(uuid.uuid4()),
        "orchestrator_run_id": arguments.get("orchestrator_run_id"),
        "agent_id": arguments.get("agent_id"),
        "elapsed_seconds": round(time.perf_counter() - started_at, 6),
        "model": _model_inventory(model),
    }


def _include_raw(
    arguments: dict[str, Any],
    payload: dict[str, Any],
    results: dict[str, Any],
) -> None:
    if bool(arguments.get("include_raw", False)):
        payload["raw_results"] = results


def _run_static_solver(model: dict[str, Any]) -> dict[str, Any]:
    from app.services.solver import run_static_analysis

    return run_static_analysis(model)


def _run_modal_solver(model: dict[str, Any], num_modes: int) -> dict[str, Any]:
    from app.services.solver import run_modal_analysis

    return run_modal_analysis(model, num_modes=num_modes)


def _run_pushover_solver(model: dict[str, Any], params: AnalysisParamsSchema) -> dict[str, Any]:
    from app.services.solver import run_pushover_analysis

    return run_pushover_analysis(
        model,
        target_displacement=params.target_displacement or 0.0,
        num_steps=params.num_steps or 100,
        control_node=params.control_node,
        control_dof=params.control_dof or 1,
        load_pattern=params.load_pattern or "linear",
    )


def _run_time_history_solver(model: dict[str, Any], params: AnalysisParamsSchema) -> dict[str, Any]:
    from app.services.solver import run_time_history

    if not params.ground_motions:
        raise ValidationError("ground_motions required for time-history analysis")
    gm_list = [
        {
            "acceleration": [a * gm.scale_factor for a in gm.acceleration],
            "dt": gm.dt,
            "direction": gm.direction,
        }
        for gm in params.ground_motions
    ]
    dt_value = params.dt or gm_list[0]["dt"]
    num_steps_value = params.num_steps or len(gm_list[0]["acceleration"])
    duration = dt_value * num_steps_value
    if duration > settings.MAX_SIMULATION_DURATION:
        raise ValidationError(
            f"Requested simulation duration ({duration:.3f}s) exceeds "
            f"limit ({settings.MAX_SIMULATION_DURATION:.3f}s)"
        )

    results = run_time_history(
        model,
        ground_motions=gm_list,
        dt=dt_value,
        num_steps=num_steps_value,
    )
    if not results.get("time"):
        raise CalculationError("Time-history produced no integration steps.")
    return results


async def _handle_validate_model(arguments: dict[str, Any]) -> list[TextContent]:
    model = _normalise_model_payload(arguments.get("model"))
    payload = {
        "status": "OK",
        "model": _model_inventory(model),
        "warnings": _warnings(model),
    }
    return _json_response(payload)


async def _handle_static(arguments: dict[str, Any]) -> list[TextContent]:
    started_at = time.perf_counter()
    model = _normalise_model_payload(arguments.get("model"))
    try:
        results = _run_static_solver(model)
    except Exception as exc:
        raise CalculationError(f"Static analysis failed: {exc}") from exc

    payload = _base_response(
        kind="static_analysis",
        model=model,
        arguments=arguments,
        started_at=started_at,
    )
    payload["summary"] = _summarise_static(results)
    payload["warnings"] = _warnings(model, "static")
    _include_raw(arguments, payload, results)
    return _json_response(payload)


async def _handle_modal(arguments: dict[str, Any]) -> list[TextContent]:
    started_at = time.perf_counter()
    model = _normalise_model_payload(arguments.get("model"))
    params = _normalise_params_payload({
        "type": "modal",
        "num_modes": arguments.get("num_modes", 3),
    })
    try:
        results = _run_modal_solver(model, params.num_modes or 3)
    except Exception as exc:
        raise CalculationError(f"Modal analysis failed: {exc}") from exc

    payload = _base_response(
        kind="modal_analysis",
        model=model,
        arguments=arguments,
        started_at=started_at,
    )
    payload["summary"] = _summarise_modal(results)
    payload["warnings"] = _warnings(model, "modal")
    _include_raw(arguments, payload, results)
    return _json_response(payload)


async def _handle_pushover(arguments: dict[str, Any]) -> list[TextContent]:
    started_at = time.perf_counter()
    model = _normalise_model_payload(arguments.get("model"))
    params = _normalise_params_payload({
        "type": "pushover",
        "target_displacement": arguments.get("target_displacement"),
        "num_steps": arguments.get("num_steps", 100),
        "control_node": arguments.get("control_node"),
        "control_dof": arguments.get("control_dof", 1),
        "load_pattern": arguments.get("load_pattern", "linear"),
    })
    try:
        results = _run_pushover_solver(model, params)
    except Exception as exc:
        raise CalculationError(f"Pushover analysis failed: {exc}") from exc

    payload = _base_response(
        kind="pushover_analysis",
        model=model,
        arguments=arguments,
        started_at=started_at,
    )
    payload["summary"] = _summarise_pushover(results)
    payload["warnings"] = _warnings(model, "pushover")
    _include_raw(arguments, payload, results)
    return _json_response(payload)


async def _handle_time_history(arguments: dict[str, Any]) -> list[TextContent]:
    started_at = time.perf_counter()
    model = _normalise_model_payload(arguments.get("model"))
    params = _normalise_params_payload({
        "type": "time_history",
        "dt": arguments.get("dt"),
        "num_steps": arguments.get("num_steps"),
        "ground_motions": arguments.get("ground_motions"),
    })
    try:
        results = _run_time_history_solver(model, params)
    except ValidationError:
        raise
    except CalculationError:
        raise
    except Exception as exc:
        raise CalculationError(f"Time-history analysis failed: {exc}") from exc

    payload = _base_response(
        kind="time_history_analysis",
        model=model,
        arguments=arguments,
        started_at=started_at,
    )
    payload["summary"] = _summarise_time_history(results)
    payload["warnings"] = _warnings(model, "time_history")
    _include_raw(arguments, payload, results)
    return _json_response(payload)


async def _handle_comparison(arguments: dict[str, Any]) -> list[TextContent]:
    started_at = time.perf_counter()
    model = _normalise_model_payload(arguments.get("model"))
    comparison_type = arguments.get("analysis_type", "pushover")
    if comparison_type not in {"pushover", "time_history"}:
        raise ValidationError("analysis_type must be 'pushover' or 'time_history'")

    params_payload: dict[str, Any] = {
        "type": comparison_type,
        "target_displacement": arguments.get("target_displacement"),
        "num_steps": arguments.get("num_steps"),
        "control_node": arguments.get("control_node"),
        "control_dof": arguments.get("control_dof", 1),
        "load_pattern": arguments.get("load_pattern", "linear"),
        "dt": arguments.get("dt"),
        "ground_motions": arguments.get("ground_motions"),
    }
    params = _normalise_params_payload(params_payload)

    try:
        results = _run_comparison(model, params, arguments)
    except Exception as exc:
        raise CalculationError(f"Comparison analysis failed: {exc}") from exc

    payload = _base_response(
        kind=f"{comparison_type}_comparison",
        model=model,
        arguments=arguments,
        started_at=started_at,
    )
    payload["comparison_type"] = comparison_type
    payload["summary"] = _comparison_summary(results, comparison_type)
    payload["warnings"] = _warnings(model, comparison_type)
    if bool(arguments.get("include_raw", False)):
        payload["raw_results"] = results
    return _json_response(payload)


def _run_comparison(
    model: dict[str, Any],
    params: AnalysisParamsSchema,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    from app.services.solver import apply_lambda_factor, generate_fixed_base_variant

    fixed_base_model = generate_fixed_base_variant(model)
    if params.type == "time_history":
        return {
            "isolated": _comparison_time_history(model, params),
            "fixed_base": _comparison_time_history(fixed_base_model, params),
            "lambda_factors": None,
        }

    isolated = _comparison_pushover(model, params)
    fixed_base = _comparison_pushover(fixed_base_model, params)
    lambda_min = arguments.get("lambda_min")
    lambda_max = arguments.get("lambda_max")
    isolated_lower = None
    isolated_upper = None
    lambda_factors = None
    if lambda_min is not None or lambda_max is not None:
        min_value = float(lambda_min if lambda_min is not None else 0.85)
        max_value = float(lambda_max if lambda_max is not None else 1.8)
        if min_value <= 0 or max_value <= 0:
            raise ValidationError("lambda_min and lambda_max must be positive")
        isolated_lower = _comparison_pushover(apply_lambda_factor(model, min_value), params)
        isolated_upper = _comparison_pushover(apply_lambda_factor(model, max_value), params)
        lambda_factors = {"min": min_value, "max": max_value}

    return {
        "isolated": isolated,
        "fixed_base": fixed_base,
        "isolated_lower": isolated_lower,
        "isolated_upper": isolated_upper,
        "lambda_factors": lambda_factors,
    }


def _comparison_pushover(model: dict[str, Any], params: AnalysisParamsSchema) -> dict[str, Any]:
    results = _run_pushover_solver(model, params)
    return {
        "summary": _summarise_pushover(results),
        "max_base_shear": results.get("max_base_shear", 0.0),
        "max_roof_displacement": results.get("max_roof_displacement", 0.0),
        "hinge_states": results.get("hinge_states", []),
        "raw": results,
    }


def _comparison_time_history(model: dict[str, Any], params: AnalysisParamsSchema) -> dict[str, Any]:
    results = _run_time_history_solver(model, params)
    summary = _summarise_time_history(results)
    return {
        "summary": summary,
        "max_base_shear": results.get("peak_base_shear", 0.0),
        "max_roof_displacement": _max_peak(summary.get("peak_node_displacements", {})),
        "raw": results,
    }


def _max_peak(values: Any) -> float:
    if not isinstance(values, dict) or not values:
        return 0.0
    return max(float(v) for v in values.values())


def _comparison_summary(results: dict[str, Any], comparison_type: str) -> dict[str, Any]:
    isolated = results.get("isolated", {})
    fixed_base = results.get("fixed_base", {})
    isolated_shear = float(isolated.get("max_base_shear", 0.0) or 0.0)
    fixed_shear = float(fixed_base.get("max_base_shear", 0.0) or 0.0)
    isolated_disp = float(isolated.get("max_roof_displacement", 0.0) or 0.0)
    fixed_disp = float(fixed_base.get("max_roof_displacement", 0.0) or 0.0)
    shear_reduction = None
    if fixed_shear:
        shear_reduction = round((1.0 - isolated_shear / fixed_shear) * 100.0, 3)

    return {
        "comparison_type": comparison_type,
        "isolated": isolated.get("summary", {}),
        "fixed_base": fixed_base.get("summary", {}),
        "max_base_shear": {
            "isolated": isolated_shear,
            "fixed_base": fixed_shear,
            "reduction_percent": shear_reduction,
        },
        "max_roof_displacement": {
            "isolated": isolated_disp,
            "fixed_base": fixed_disp,
        },
        "lambda_factors": results.get("lambda_factors"),
        "lambda_lower": (results.get("isolated_lower") or {}).get("summary"),
        "lambda_upper": (results.get("isolated_upper") or {}).get("summary"),
    }


MODEL_SCHEMA = {
    "type": "object",
    "description": (
        "IsoVis structural model JSON. Backend snake_case or frontend camelCase accepted."
    ),
}

COMMON_META_SCHEMA = {
    "orchestrator_run_id": {
        "type": "string",
        "description": "Optional upstream orchestrator correlation ID.",
    },
    "agent_id": {
        "type": "string",
        "description": "Optional calling agent identifier.",
    },
    "include_raw": {
        "type": "boolean",
        "default": False,
        "description": "Include full solver result payload. Defaults to compact summary only.",
    },
}

VALIDATE_MODEL_TOOL = Tool(
    name="validate_isovis_model",
    description="Validate an IsoVis structural model and return inventory plus warnings.",
    inputSchema={
        "type": "object",
        "properties": {"model": MODEL_SCHEMA},
        "required": ["model"],
    },
)

STATIC_TOOL = Tool(
    name="run_static_analysis",
    description="Run IsoVis static analysis on a supplied structural model.",
    inputSchema={
        "type": "object",
        "properties": {"model": MODEL_SCHEMA, **COMMON_META_SCHEMA},
        "required": ["model"],
    },
)

MODAL_TOOL = Tool(
    name="run_modal_analysis",
    description="Run IsoVis modal analysis and return periods/frequencies.",
    inputSchema={
        "type": "object",
        "properties": {
            "model": MODEL_SCHEMA,
            "num_modes": {"type": "integer", "default": 3, "minimum": 1},
            **COMMON_META_SCHEMA,
        },
        "required": ["model"],
    },
)

PUSHOVER_TOOL = Tool(
    name="run_pushover_analysis",
    description="Run IsoVis pushover analysis and return capacity/hinge summary.",
    inputSchema={
        "type": "object",
        "properties": {
            "model": MODEL_SCHEMA,
            "target_displacement": {"type": "number", "description": "Target roof displacement."},
            "num_steps": {"type": "integer", "default": 100, "minimum": 1},
            "control_node": {"type": "integer", "minimum": 1},
            "control_dof": {"type": "integer", "default": 1, "minimum": 1, "maximum": 3},
            "load_pattern": {
                "type": "string",
                "enum": ["linear", "first_mode"],
                "default": "linear",
            },
            **COMMON_META_SCHEMA,
        },
        "required": ["model", "target_displacement"],
    },
)

TIME_HISTORY_TOOL = Tool(
    name="run_time_history_analysis",
    description="Run IsoVis nonlinear time-history analysis with ground motion input.",
    inputSchema={
        "type": "object",
        "properties": {
            "model": MODEL_SCHEMA,
            "dt": {"type": "number", "exclusiveMinimum": 0},
            "num_steps": {"type": "integer", "minimum": 1},
            "ground_motions": {
                "type": "array",
                "items": {"type": "object"},
                "description": (
                    "Ground motion records with dt, acceleration, direction, scale_factor."
                ),
            },
            **COMMON_META_SCHEMA,
        },
        "required": ["model", "dt", "num_steps", "ground_motions"],
    },
)

COMPARISON_TOOL = Tool(
    name="run_isolated_vs_fixed_comparison",
    description="Run isolated-vs-fixed comparison for pushover or time-history analysis.",
    inputSchema={
        "type": "object",
        "properties": {
            "model": MODEL_SCHEMA,
            "analysis_type": {
                "type": "string",
                "enum": ["pushover", "time_history"],
                "default": "pushover",
            },
            "target_displacement": {"type": "number"},
            "num_steps": {"type": "integer", "minimum": 1},
            "control_node": {"type": "integer", "minimum": 1},
            "control_dof": {"type": "integer", "default": 1, "minimum": 1, "maximum": 3},
            "load_pattern": {
                "type": "string",
                "enum": ["linear", "first_mode"],
                "default": "linear",
            },
            "dt": {"type": "number", "exclusiveMinimum": 0},
            "ground_motions": {"type": "array", "items": {"type": "object"}},
            "lambda_min": {"type": "number", "default": 0.85},
            "lambda_max": {"type": "number", "default": 1.8},
            **COMMON_META_SCHEMA,
        },
        "required": ["model"],
    },
)


def register(registry: ToolRegistry) -> None:
    """Register IsoVis analysis tools."""
    registry.register_instructions("isovis-analysis", INSTRUCTIONS)
    registry.register(ToolDefinition(tool=VALIDATE_MODEL_TOOL, handler=_handle_validate_model))
    registry.register(ToolDefinition(tool=STATIC_TOOL, handler=_handle_static))
    registry.register(ToolDefinition(tool=MODAL_TOOL, handler=_handle_modal))
    registry.register(ToolDefinition(tool=PUSHOVER_TOOL, handler=_handle_pushover))
    registry.register(ToolDefinition(tool=TIME_HISTORY_TOOL, handler=_handle_time_history))
    registry.register(ToolDefinition(tool=COMPARISON_TOOL, handler=_handle_comparison))
