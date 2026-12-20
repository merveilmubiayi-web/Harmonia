from decimal import Decimal

import pytest

from app.services.scenario_simulation import (
    ScenarioInput, SimulationInputError, compare_scenarios, simulate_scenarios,
)


def test_simulation_calculates_projection_and_net_delta():
    result = simulate_scenarios([ScenarioInput("Croissance", Decimal("1000"), Decimal("15"), Decimal("50"))])[0]
    assert result.projected == Decimal("1150.00")
    assert result.delta == Decimal("150.00")
    assert result.net_delta == Decimal("100.00")


def test_comparison_ranks_scenarios_and_discloses_limits():
    rows = simulate_scenarios([
        ScenarioInput("A", 100, 10, 5),
        ScenarioInput("B", 100, 20, 30),
    ])
    comparison = compare_scenarios(rows)
    assert comparison["ranking"] == ["A", "B"]
    assert len(comparison["limitations"]) >= 3


@pytest.mark.parametrize("items", [
    [],
    [ScenarioInput("A", -1, 10)],
    [ScenarioInput("A", 100, -101)],
    [ScenarioInput("A", 100, 1001)],
    [ScenarioInput("A", 100, 10), ScenarioInput("a", 50, 5)],
])
def test_invalid_scenarios_are_rejected(items):
    with pytest.raises(SimulationInputError):
        simulate_scenarios(items)


def test_simulation_rejects_more_than_twenty_scenarios():
    items = [ScenarioInput(f"S{i}", 100, 1) for i in range(21)]
    with pytest.raises(SimulationInputError, match="20 scénarios"):
        simulate_scenarios(items)
