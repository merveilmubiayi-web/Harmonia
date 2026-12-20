"""Simulation déterministe de scénarios métier, sans effet externe.

Les résultats sont des projections calculées à partir d'hypothèses explicites ;
ce module ne lit/écrit aucune donnée métier et ne déclenche aucune action.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Iterable


class SimulationInputError(ValueError):
    """Une hypothèse est absente, invalide ou hors limites."""


@dataclass(frozen=True)
class ScenarioInput:
    name: str
    baseline: Decimal
    change_percent: Decimal
    cost: Decimal = Decimal("0")


@dataclass(frozen=True)
class ScenarioResult:
    name: str
    baseline: Decimal
    projected: Decimal
    delta: Decimal
    cost: Decimal
    net_delta: Decimal
    change_percent: Decimal


def _decimal(value: Decimal | int | float | str, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise SimulationInputError(f"{field}: valeur numérique invalide") from exc
    if not result.is_finite():
        raise SimulationInputError(f"{field}: la valeur doit être finie")
    return result


def simulate_scenarios(items: Iterable[ScenarioInput]) -> list[ScenarioResult]:
    """Calcule les projections et variations nettes de plusieurs scénarios.

    `baseline` et `cost` sont exprimés dans la même unité monétaire ou métier.
    `change_percent` est un pourcentage (ex. 12 signifie +12 %).
    Les valeurs négatives sont admises pour représenter une baisse ou un gain net négatif.
    """
    scenarios = list(items)
    if not scenarios:
        raise SimulationInputError("Au moins un scénario est requis")
    if len(scenarios) > 20:
        raise SimulationInputError("La simulation est limitée à 20 scénarios")
    names: set[str] = set()
    results: list[ScenarioResult] = []
    for index, item in enumerate(scenarios, start=1):
        name = item.name.strip() if isinstance(item.name, str) else ""
        if not name or len(name) > 100:
            raise SimulationInputError(f"scénario {index}: nom requis (100 caractères maximum)")
        if name.casefold() in names:
            raise SimulationInputError(f"Nom de scénario en double : {name}")
        names.add(name.casefold())
        baseline = _decimal(item.baseline, f"{name}.baseline")
        percent = _decimal(item.change_percent, f"{name}.change_percent")
        cost = _decimal(item.cost, f"{name}.cost")
        if baseline < 0 or cost < 0:
            raise SimulationInputError(f"{name}: baseline et coût doivent être positifs ou nuls")
        if percent < Decimal("-100") or percent > Decimal("1000"):
            raise SimulationInputError(f"{name}: variation autorisée entre -100 % et +1000 %")
        projected = (baseline * (Decimal("1") + percent / Decimal("100"))).quantize(Decimal("0.01"))
        delta = (projected - baseline).quantize(Decimal("0.01"))
        results.append(ScenarioResult(name, baseline, projected, delta, cost,
                                      (delta - cost).quantize(Decimal("0.01")), percent))
    return results


def compare_scenarios(results: Iterable[ScenarioResult]) -> dict[str, object]:
    """Produit un classement indicatif par variation nette, sans choisir à la place."""
    rows = list(results)
    if not rows:
        raise SimulationInputError("Aucun résultat à comparer")
    ranked = sorted(rows, key=lambda row: row.net_delta, reverse=True)
    return {
        "ranking": [row.name for row in ranked],
        "best_net_delta": str(ranked[0].net_delta),
        "worst_net_delta": str(ranked[-1].net_delta),
        "results": [
            {"name": row.name, "baseline": str(row.baseline), "projected": str(row.projected),
             "delta": str(row.delta), "cost": str(row.cost), "net_delta": str(row.net_delta),
             "change_percent": str(row.change_percent)}
            for row in ranked
        ],
        "limitations": [
            "Projection arithmétique fondée uniquement sur les hypothèses fournies.",
            "Aucune probabilité, causalité ou garantie de résultat n'est estimée.",
            "Les coûts indirects, taxes et effets externes ne sont pas inclus sauf s'ils sont saisis.",
        ],
    }
