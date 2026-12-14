"""Compact Pydantic output models for ToolBox24 MCP tools."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ConvertResult(BaseModel):
    value: float | str
    value_exact: str
    from_unit: str
    to_unit: str
    category: str
    si_derivation_proof: dict[str, Any] | None = None
    citation: dict[str, str]
    is_active_route: bool
    note: str | None = None
