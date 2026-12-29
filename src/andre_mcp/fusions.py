"""Outil `simulate_fusions` : appelle les calculs de `fusion_simulator.py` et met en forme."""

from collections.abc import Callable
from types import ModuleType

import duckdb

from andre_mcp import schemas
from andre_mcp.demande import verifier

Reponse = tuple[str, schemas.ResultatFusions]


def preparer(
    fs: ModuleType, action: str, election_id: str, commune_code: str, report_rate: float
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    requis = {"election_id": election_id, "commune_code": commune_code}
    verifier(action, {"status": requis, "simulate": requis})

    def statuts(con: duckdb.DuckDBPyConnection) -> Reponse:
        donnees = fs.statuses_to_dict(fs.analyze_t1_results(con, election_id, commune_code))
        return fs.en_json(donnees), schemas.StatutsListes(**requis, **donnees)

    def simulation(con: duckdb.DuckDBPyConnection) -> Reponse:
        scenarios = fs.run_all_scenarios(con, election_id, commune_code, report_rate=report_rate)
        donnees = fs.scenarios_to_dict(scenarios)
        return fs.en_json(donnees), schemas.SimulationFusions(
            **requis,
            report_rate=report_rate,
            acquise_au_premier_tour=not scenarios,
            scenarios=donnees.get("scenarios", []),
            note=donnees.get("message"),
        )

    return {"status": statuts, "simulate": simulation}[action]
