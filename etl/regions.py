"""US Census Bureau four-region map (50 states plus DC, with DC in the South)."""

from __future__ import annotations

_REGIONS = {
    "Northeast": "CT ME MA NH RI VT NJ NY PA",
    "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
    "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX",
    "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA",
}

CENSUS_REGION: dict[str, str] = {
    state: region for region, states in _REGIONS.items() for state in states.split()
}


def census_region(state: str | None) -> str | None:
    """Census region for a two-letter state code (any case); None for unknown codes."""
    if state is None:
        return None
    return CENSUS_REGION.get(state.strip().upper())
