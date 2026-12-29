"""Actions « panel » de query_elections : sorties structurées, erreurs et délai (kata 9yfe,
lot 3). Données : voir `tests/extrait_elections.py`.

Usage :
    uv run pytest andre-mcp/tests/test_panels_structure.py
"""

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent.parent
sys.path[:0] = [str(RACINE / "andre-mcp" / "src"), str(RACINE), str(RACINE / "tests")]

import extrait_elections  # noqa: E402
import query_elections  # noqa: E402
from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402
from test_panels_sorties_figees import SORTIES, sans_chemin  # noqa: E402

import andre_mcp.server as serveur  # noqa: E402
from andre_mcp.elections import PANELS  # noqa: E402

FIGEES = json.loads(SORTIES.read_text(encoding="utf-8"))
REQUETE_SANS_FIN = "SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a.range * b.range % 7 = 3"


@pytest.fixture(scope="module")
def chemin(tmp_path_factory):
    return extrait_elections.construire(tmp_path_factory.mktemp("base") / "elections.duckdb")


@pytest.fixture(autouse=True)
def base(chemin, monkeypatch):
    monkeypatch.setattr(query_elections, "get_db_path", lambda: chemin)
    monkeypatch.setattr(serveur, "borne_threads", lambda: 1)  # ordre stable des ex æquo


def appeler(*appels: dict) -> list:
    """Appels simultanés, par le vrai protocole (le client valide aussi le schéma de sortie)."""
    async def _run():
        async with create_connected_server_and_client_session(serveur.create_server()._mcp_server) as client:
            await client.list_tools()
            return await asyncio.gather(*(client.call_tool("query_elections", a) for a in appels))
    return asyncio.run(_run())


def structure(reponse) -> dict:
    assert not reponse.isError, reponse.content[0].text
    return reponse.structuredContent["result"]


# (arguments, commande figée, le texte MCP est-il le JSON de la CLI ?)
CAS = [
    ({"action": "compare_elections", "election_id": "2024_euro_t1", "compare_to_election": "2019_euro_t1",
      "commune_code": "13022"}, "--election 2024_euro_t1 --compare-to 2019_euro_t1 --commune 13022", False),
    ({"action": "compare_elections", "election_id": "2024_euro_t1", "compare_to_election": "2019_euro_t1",
      "commune_code": "13028", "candidate_name": "ecolog"},
     "--election 2024_euro_t1 --compare-to 2019_euro_t1 --commune 13028 --candidate ecolog", False),
    ({"action": "compare_elections", "election_id": "2024_legi_t1", "compare_to_election": "2022_pres_t1",
      "commune_code": "ZA120"}, "--election 2024_legi_t1 --compare-to 2022_pres_t1 --commune ZA120", False),
    ({"action": "query_all_circonscriptions", "election_id": "2024_legi_t2", "departement_code": "13"},
     "--election 2024_legi_t2 --all-circonscriptions --departement 13", False),
    ({"action": "vote_reserve", "commune_code": "13028", "famille": "Gauche"},
     "--vote-reserve --commune 13028 --famille Gauche", True),
    ({"action": "select_communes", "departement_code": "13", "population_min": 30000},
     "--select-communes --departement 13 --population-min 30000", True),
    ({"action": "select_communes", "epci": "Aix-Marseille", "population_max": 1000, "sort_by": "population",
      "order": "asc"},
     "--select-communes --epci 'Aix-Marseille' --population-max 1000 --sort-by population --order asc", True),
    ({"action": "select_communes", "departement_code": "13,69"}, "--select-communes --departement 13,69", True),
    ({"action": "select_communes", "commune_codes": "13022,13028,ZA120", "election_id": "2024_legi_t1",
      "commune_metric": "participation"},
     "--select-communes --commune-codes 13022,13028,ZA120 --election 2024_legi_t1 --commune-metric participation",
     True),
    ({"action": "select_communes", "departement_code": "13", "election_id": "2024_legi_t1",
      "commune_metric": "famille:Gauche,abstention", "condition": "above_average"},
     "--select-communes --departement 13 --election 2024_legi_t1 --commune-metric 'famille:Gauche,abstention'"
     " --condition above_average", True),
    ({"action": "select_communes", "departement_code": "13", "election_id": "2020_muni_t1",
      "commune_metric": "winner_margin", "limit": 3},
     "--select-communes --departement 13 --election 2020_muni_t1 --commune-metric winner_margin --limit 3", True),
    ({"action": "cross_election_panel", "elections": "2022_pres_t1,2024_legi_t1", "commune_code": "13022",
      "famille": "Gauche"},
     "--cross-election --elections 2022_pres_t1,2024_legi_t1 --commune 13022 --famille Gauche", True),
    ({"action": "cross_election_panel", "elections": "2019_euro_t1,2024_euro_t1",
      "commune_codes": "13022,13028,2A004", "famille": "Gauche,Extrême droite", "group_by": "departement"},
     "--cross-election --elections 2019_euro_t1,2024_euro_t1 --commune-codes 13022,13028,2A004"
     " --famille 'Gauche,Extrême droite' --group-by departement", True),
    ({"action": "cross_election_panel", "elections": "2020_muni_t1,2024_legi_t1", "departement_code": "13",
      "nuance_code": "UG,ZZZ", "group_by": "region"},
     "--cross-election --elections 2020_muni_t1,2024_legi_t1 --departement 13 --nuance 'UG,ZZZ' --group-by region",
     True),
    ({"action": "bureau_breakdown", "commune_code": "13022", "election_id": "2024_legi_t1"},
     "--bureau-breakdown --commune 13022 --election 2024_legi_t1", True),
    ({"action": "bureau_breakdown", "commune_code": "13028", "election_id": "2022_pres_t1", "top_n": 3,
      "with_sociodem": True},
     "--bureau-breakdown --commune 13028 --election 2022_pres_t1 --top-n 3 --with-sociodem", True),
]


@pytest.mark.parametrize("arguments, commande, texte_json", CAS, ids=[c for _, c, _ in CAS])
def test_identique_a_la_cli(arguments, commande, texte_json):
    """Même texte que la CLI ; mêmes champs et valeurs que `--json`, `null` pour une donnée absente."""
    [reponse] = appeler(arguments)
    en_json = FIGEES[f"{commande} --json"]["stdout"]
    texte = en_json if texte_json else FIGEES[commande]["stdout"]
    assert sans_chemin(reponse.content[0].text) == texte.strip()
    attendu = json.loads(en_json, parse_constant=lambda _: None)
    resultat = structure(reponse)
    assert resultat["action"] == arguments["action"]
    fichier = resultat.get("data_file")
    assert {k: sans_chemin(v) if k == "data_file" else v for k, v in resultat.items() if k in attendu} == attendu
    if fichier:
        assert len(json.loads(Path(fichier).read_text())) == (
            resultat["n_bureaux"] if "n_bureaux" in resultat
            else resultat["n_communes"] * len(resultat.get("sujets") or [1]))
        Path(fichier).unlink()


def test_scrutin_sans_donnees_signale():
    """Un scrutin absent du territoire donne des zéros : la sortie structurée dit que ce n'en sont pas."""
    absent, complet = appeler(
        {"action": "compare_elections", "election_id": "2024_euro_t1", "compare_to_election": "2004_euro_t1",
         "commune_code": "13022"}, CAS[0][0])
    assert structure(absent)["scrutins_sans_donnees"] == ["2004_euro_t1"]
    assert "ne sont pas des scores" in structure(absent)["note"]
    assert structure(complet)["scrutins_sans_donnees"] == []


@pytest.mark.parametrize("arguments, message", [
    ({"action": "compare_elections", "election_id": "2024_euro_t1", "commune_code": "13022"},
     "compare_to_election requis"),
    ({"action": "compare_elections", "election_id": "2024_euro_t1", "compare_to_election": "2019_euro_t1"},
     "commune_code ou departement_code requis"),
    ({"action": "query_all_circonscriptions", "departement_code": "13"}, "election_id requis"),
    ({"action": "query_all_circonscriptions", "election_id": "2024_euro_t1", "commune_code": "13022"},
     "législatives uniquement"),
    ({"action": "query_all_circonscriptions", "election_id": "2024_legi_t1", "commune_code": "99999"},
     "Aucune circonscription"),
    ({"action": "query_all_circonscriptions", "election_id": "2024_legi_t1", "departement_code": "99"},
     "Aucune circonscription trouvée pour le département 99"),
    ({"action": "vote_reserve", "commune_code": "13055"}, "famille requis"),
    ({"action": "vote_reserve", "commune_code": "99999", "famille": "Gauche"}, "Aucun scrutin"),
    ({"action": "select_communes", "departement_code": "99"}, "Aucune commune"),
    ({"action": "select_communes", "departement_code": "13", "commune_metric": "abstention"}, "election_id requis"),
    ({"action": "select_communes", "election_id": "2024_legi_t1", "condition": ">10"}, "commune_metric requis"),
    ({"action": "select_communes", "election_id": "2024_legi_t1", "commune_metric": "inconnue"},
     "métrique inconnue"),
    ({"action": "select_communes", "election_id": "2024_legi_t1", "commune_metric": "abstention",
      "condition": "=10"}, "condition inconnue"),
    ({"action": "select_communes", "departement_code": "13", "order": "haut"}, "order doit valoir"),
    ({"action": "cross_election_panel", "elections": "2024_legi_t1", "departement_code": "13"},
     "famille ou nuance_code requis"),
    ({"action": "cross_election_panel", "famille": "Gauche"}, "elections requis"),
    ({"action": "cross_election_panel", "elections": "2024_legi_t1", "famille": "Gauche", "group_by": "epci"},
     "group_by doit valoir"),
    ({"action": "cross_election_panel", "elections": "2024_legi_t1", "famille": "Gauche", "departement_code": "99"},
     "Aucune commune"),
    ({"action": "bureau_breakdown", "election_id": "2024_legi_t1"}, "commune_code requis"),
    ({"action": "bureau_breakdown", "election_id": "2024_legi_t1", "commune_code": "99999"}, "Aucune donnée"),
])
def test_erreur_signalee(arguments, message):
    [reponse] = appeler(arguments)
    assert reponse.isError
    assert reponse.content[0].text.startswith("Erreur : ") and message in reponse.content[0].text


def test_donnees_non_installees(monkeypatch, tmp_path):
    monkeypatch.setattr(query_elections, "get_db_path", lambda: tmp_path / "absente.duckdb")
    [reponse] = appeler(CAS[0][0])
    assert reponse.isError and "not found" in reponse.content[0].text


@pytest.mark.parametrize("arguments", [CAS[i][0] for i in (0, 3, 4, 8, 11, 14)],
                         ids=lambda a: a["action"])
def test_calcul_trop_long_interrompu(monkeypatch, arguments):
    """L'interruption n'est avalée par aucun `except` et la place est rendue."""
    garde = threading.BoundedSemaphore(1)
    monkeypatch.setattr(serveur, "_garde_lourds", garde)
    monkeypatch.setattr(serveur, "_CALCUL_DUREE_MAX", 0.3)
    ouvrir = query_elections.get_connection

    class Lente:
        def __init__(self, con):
            self.con = con

        def execute(self, *_):
            return self.con.execute(REQUETE_SANS_FIN)

        def __getattr__(self, nom):
            return getattr(self.con, nom)

    monkeypatch.setattr(query_elections, "get_connection", lambda **k: Lente(ouvrir(**k)))
    debut = time.monotonic()
    [reponse] = appeler(arguments)
    assert time.monotonic() - debut < 5
    assert reponse.isError and "délai (0.3 s)" in reponse.content[0].text
    assert garde.acquire(timeout=2)


def test_actions_non_portees_une_a_la_fois(monkeypatch):
    """Elles lancent encore un sous-processus : l'une après l'autre, sans bloquer les panels."""
    verrou, en_cours, maximum, panel_fini = threading.Lock(), 0, 0, threading.Event()

    def faux_script(script, args):
        nonlocal en_cours, maximum
        with verrou:
            en_cours += 1
            maximum = max(maximum, en_cours)
        assert panel_fini.wait(10), "un sous-processus bloque la boucle"
        with verrou:
            en_cours -= 1
        return "Liste" if "--list-elections" in args else "Erreur : refus"

    calculer = query_elections.calculer_comparaison
    monkeypatch.setattr(serveur, "_run_script", faux_script)
    monkeypatch.setattr(query_elections, "calculer_comparaison",
                        lambda *a: (calculer(*a), panel_fini.set())[0])
    *listes, refus, _ = appeler(*[{"action": "list_elections"}] * 4,
                                {"action": "query_results", "election_id": "x"}, CAS[0][0])
    assert maximum == 1
    assert [structure(r) for r in listes] == [{"action": "list_elections", "texte": "Liste"}] * 4
    assert refus.isError and refus.content[0].text == "Erreur : refus"


def test_actions_documentees():
    """Le modèle choisit l'action d'après la description de l'outil."""
    outils = {o.name: o for o in asyncio.run(serveur.create_server().list_tools())}
    assert all(action in outils["query_elections"].description for action in PANELS)
    assert "anyOf" in json.dumps(outils["query_elections"].outputSchema)


def test_appels_simultanes():
    reponses = appeler(*[a for a, _, _ in CAS] * 2)
    assert [structure(r)["action"] for r in reponses] == [a["action"] for a, _, _ in CAS] * 2
