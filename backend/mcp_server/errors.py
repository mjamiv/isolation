"""Shared MCP-layer exceptions."""

from __future__ import annotations


class ValidationError(ValueError):
    """Input validation failed before solver execution."""


class CalculationError(RuntimeError):
    """Solver execution failed after inputs were accepted."""
