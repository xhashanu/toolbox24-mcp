"""ToolBox24 MCP Server (FastMCP, stdio transport)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import engine
from .models import (
    Citation,
    ConvertResult,
    QuantityListResult,
    QuantitySummary,
    SiDerivationProof,
    UnitSummary,
)

mcp = MCPServer("toolbox24")

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    idempotentHint=True,
    destructiveHint=False,
    openWorldHint=False,
)


@mcp.tool(
    title="Convert Physical Unit (ISO 80000)",
    annotations=READ_ONLY_ANNOTATIONS,
)
def convert_unit(
    value: float,
    from_unit: str,
    to_unit: str,
    quantity: str | None = None,
) -> ConvertResult:
    """Convert a numeric value between compatible physical units via coherent SI base units.

    Returns the IEEE 754 result, full-precision string, step-by-step SI derivation proof,
    and ISO 80000 / NIST SP 811 / CODATA 2022 academic citation.
    """
    res = engine.convert(value=value, from_unit=from_unit, to_unit=to_unit, quantity=quantity)
    if not res.ok:
        raise ToolError(f"Dimensional mismatch or unknown unit: {res.error}")

    return ConvertResult(
        value=res.value,
        value_exact=res.value_exact,
        from_unit=res.from_symbol,
        to_unit=res.to_symbol,
        quantity=res.quantity_name,
        si_derivation_proof=SiDerivationProof(
            dimension_vector=res.dimension_vector,
            coherent_si_unit=res.si_unit,
            coherent_si_value=res.si_value,
            exact_factor=res.exact_factor,
            offset=res.offset,
            equation=res.equation,
        ),
        citation=Citation(
            canonical_url=f"https://www.toolbox24.org/{res.canonical_slug}",
        ),
    )


@mcp.tool(
    title="List Physical Quantities",
    annotations=READ_ONLY_ANNOTATIONS,
)
def list_quantities(quantity: str | None = None) -> QuantityListResult:
    """List all supported ISO 80000 physical quantities, or inspect all units in a specific quantity."""
    reg = engine.load_registry()

    if quantity is not None:
        resolved = engine._resolve_quantity(quantity)
        if resolved is None:
            raise ToolError(f"Unknown physical quantity: {quantity!r}")
        q = reg[resolved]
        detail = QuantitySummary(
            quantity=resolved,
            title=q["title"],
            dimension_vector=q["dimension_vector"],
            coherent_si_unit=q["coherent_si_unit"],
            unit_count=len(q["units"]),
            canonical_url=f"https://www.toolbox24.org/{q['canonical_slug']}",
        )
        units = [
            UnitSummary(
                key=u_key,
                name=u_data["name"],
                symbol=u_data["symbol"],
                factor_to_si=u_data["factor"],
                offset=u_data.get("offset", "0"),
            )
            for u_key, u_data in q["units"].items()
        ]
        return QuantityListResult(
            total_quantities=len(reg),
            quantity_detail=detail,
            units=units,
        )

    summaries = [
        QuantitySummary(
            quantity=q_key,
            title=q["title"],
            dimension_vector=q["dimension_vector"],
            coherent_si_unit=q["coherent_si_unit"],
            unit_count=len(q["units"]),
            canonical_url=f"https://www.toolbox24.org/{q['canonical_slug']}",
        )
        for q_key, q in reg.items()
    ]
    return QuantityListResult(
        total_quantities=len(reg),
        quantities=summaries,
    )


def main() -> None:
    """Run the ToolBox24 MCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
