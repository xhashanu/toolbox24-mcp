"""Pydantic output schemas for ToolBox24 MCP tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SiDerivationProof(BaseModel):
    """Step-by-step SI derivation proof for a physical unit conversion."""

    dimension_vector: str = Field(description="ISQ dimensional formula, e.g. [M L² T⁻²]")
    coherent_si_unit: str = Field(description="Intermediate coherent SI unit symbol")
    coherent_si_value: float = Field(description="Value in coherent SI base unit")
    exact_factor: str = Field(description="Published conversion factor from source unit to coherent SI")
    offset: float = Field(description="Affine offset of source unit (0 for linear scales)")
    equation: str = Field(description="Human-auditable step-by-step SI derivation")


class Citation(BaseModel):
    """Academic and metrological citation metadata."""

    standard: Literal["ISO 80000"] = "ISO 80000"
    nist_reference: Literal["NIST SP 811"] = "NIST SP 811"
    codata_version: Literal["2022"] = "2022"
    canonical_url: str = Field(description="Canonical ToolBox24 reference URL")


class ConvertResult(BaseModel):
    """Structured result of convert_unit."""

    value: float = Field(description="IEEE 754 double-precision converted value")
    value_exact: str = Field(description="Full-precision decimal or scientific string")
    from_unit: str = Field(description="Resolved source unit symbol")
    to_unit: str = Field(description="Resolved target unit symbol")
    quantity: str = Field(description="ISO 80000 physical quantity key")
    si_derivation_proof: SiDerivationProof
    citation: Citation


class UnitSummary(BaseModel):
    """Summary of a single unit within a quantity."""

    key: str
    name: str
    symbol: str
    factor_to_si: str
    offset: str


class QuantitySummary(BaseModel):
    """Summary of a physical quantity category."""

    quantity: str
    title: str
    dimension_vector: str
    coherent_si_unit: str
    unit_count: int
    canonical_url: str


class QuantityListResult(BaseModel):
    """Structured result of list_quantities."""

    total_quantities: int
    quantities: list[QuantitySummary] | None = None
    quantity_detail: QuantitySummary | None = None
    units: list[UnitSummary] | None = None
