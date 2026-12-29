"""Outil `query_sociodem` : sorties structurées, erreurs, délai et concurrence (kata 9yfe).

Tourne sans les données complètes, sur l'extrait réel de `tests/fixtures/sociodem`.

Usage :
    uv run pytest andre-mcp/tests/test_sociodem_structure.py
"""

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent.parent
sys.path[:0] = [str(RACINE / "andre-mcp" / "src"), str(RACINE)]

import query_sociodem as qs  # noqa: E402
from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402

import andre_mcp.server as serveur  # noqa: E402

FIXTURES = RACINE / "tests" / "fixtures" / "sociodem"
SORTIES = json.loads((FIXTURES / "sorties_figees.json").read_text(encoding="utf-8"))

# Assez longue pour ne jamais finir pendant un test.
REQUETE_SANS_FIN = "SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a.range * b.range % 7 = 3"


@pytest.fixture(autouse=True)
def extrait(monkeypatch):
    monkeypatch.setattr(qs, "DB_PATH", FIXTURES / "absente.duckdb")
    monkeypatch.setattr(qs, "BV_PARQUET", FIXTURES / "bv_extrait.parquet")


def appeler(*appels: dict) -> list:
    """Appels simultanés, par le vrai protocole (le client valide aussi le schéma de sortie)."""
    async def _run():
        async with create_connected_server_and_client_session(serveur.create_server()._mcp_server) as client:
            await client.list_tools()
            return await asyncio.gather(*(client.call_tool("query_sociodem", a) for a in appels))
    return asyncio.run(_run())


def structure(reponse) -> dict:
    assert not reponse.isError, reponse.content[0].text
    return reponse.structuredContent["result"]


@pytest.mark.parametrize("arguments, commande", [
    ({"action": "list_variables"}, "--list-variables"),
    ({"action": "profile", "commune_code": "13022"}, "--commune 13022 --profile"),
    ({"action": "profile", "commune_code": "69123"}, "--commune 69123 --profile"),
    ({"action": "profile", "commune_code": "ZA120"}, "--commune ZA120 --profile"),
    ({"action": "indices", "commune_code": "13022"}, "--commune 13022 --indices"),
    ({"action": "rank", "commune_code": "13022", "variable": "pct_cadres"},
     "--commune 13022 --rank-by pct_cadres"),
    ({"action": "compare", "commune_codes": "13022,69123"}, "--compare 13022,69123"),
])
def test_texte_identique_a_la_cli(arguments, commande):
    [reponse] = appeler(arguments)
    assert structure(reponse)["action"] == arguments["action"]
    assert reponse.content[0].text == SORTIES[commande]["stdout"].strip()


def test_valeurs_identiques_au_json_de_la_cli():
    profil, comparaison, classement = appeler(
        {"action": "profile", "commune_code": "69123"},
        {"action": "compare", "commune_codes": "13022,69123"},
        {"action": "rank", "commune_code": "13022", "variable": "pct_cadres"},
    )
    attendu = json.loads(SORTIES["--commune 69123 --profile --json"]["stdout"])
    assert structure(profil)["nb_bureaux"] == attendu["nb_bv"] == 304
    assert structure(profil)["valeurs"] == pytest.approx(attendu["profile"], rel=1e-9)
    assert structure(profil)["source"] == attendu["source"]

    attendu = json.loads(SORTIES["--compare 13022,69123 --json"]["stdout"])["results"]
    for obtenu, reference in zip(structure(comparaison)["territoires"], attendu, strict=True):
        assert (obtenu["territoire"], obtenu["nb_bureaux"]) == (reference.pop("label"), reference.pop("nb_bv"))
        assert obtenu["valeurs"] == pytest.approx(reference, rel=1e-9)

    attendu = json.loads(SORTIES["--commune 13022 --rank-by pct_cadres --json"]["stdout"])["results"]
    bureaux = structure(classement)["bureaux"]
    assert [b["id_brut_miom"] for b in bureaux] == [a["id_brut_miom"] for a in attendu]
    assert [b["valeur"] for b in bureaux] == pytest.approx([a["pct_cadres"] for a in attendu], rel=1e-9)


def test_classement_par_population():
    """La variable classée est aussi une colonne fixe de la requête."""
    [r] = appeler({"action": "rank", "commune_code": "13022", "variable": "pop_estimee", "order": "asc"})
    valeurs = [b["valeur"] for b in structure(r)["bureaux"]]
    assert len(valeurs) == 7 and valeurs == sorted(valeurs)


def test_valeur_absente_rendue_null():
    """Une commune d'un seul bureau n'est pas agrégée : ses valeurs absentes restent absentes."""
    import duckdb
    from andre_mcp import sociodem

    con = duckdb.connect()
    con.execute(f"""CREATE TABLE bv_sociodemographique AS SELECT * FROM '{FIXTURES / "bv_extrait.parquet"}'
                    WHERE id_brut_miom = '13022_0001'""")
    _, donnees = sociodem.preparer(qs, "profile", "13022", None, None, None)(con)
    valeurs = donnees.model_dump(mode="json")["valeurs"]
    assert valeurs["GI21"] is None
    assert valeurs["MED21"] == pytest.approx(24_838.6, abs=0.1)


@pytest.mark.parametrize("arguments, champ", [
    ({"action": "profile", "commune_code": "99999"}, "valeurs"),
    ({"action": "indices", "commune_code": "99999"}, "bureaux"),
    ({"action": "rank", "commune_code": "97120", "variable": "MED21"}, "bureaux"),
])
def test_donnee_absente_signalee_sans_erreur(arguments, champ):
    [reponse] = appeler(arguments)
    resultat = structure(reponse)
    assert not resultat[champ]
    assert resultat["note"] and resultat["note"] == reponse.content[0].text


@pytest.mark.parametrize("arguments, message", [
    ({"action": "inconnue"}, "action inconnue"),
    ({"action": "profile"}, "commune_code requis"),
    ({"action": "rank", "commune_code": "13022"}, "variable requis"),
    ({"action": "rank", "commune_code": "13022", "variable": "nimporte"}, "Variable inconnue"),
    ({"action": "rank", "commune_code": "13022", "variable": "MED21", "order": "haut"}, "order"),
    ({"action": "compare", "commune_codes": "13022"}, "format attendu"),
    ({"action": "compare", "commune_codes": "13022,99999"}, "Pas de données pour 99999"),
])
def test_erreur_signalee(arguments, message):
    [reponse] = appeler(arguments)
    assert reponse.isError
    assert reponse.content[0].text.startswith("Erreur : ") and message in reponse.content[0].text


def test_donnees_non_installees(monkeypatch):
    monkeypatch.setattr(qs, "BV_PARQUET", FIXTURES / "absent.parquet")
    [reponse] = appeler({"action": "profile", "commune_code": "13022"})
    assert reponse.isError and "download_sociodem_data.py" in reponse.content[0].text


def test_schema_declare_et_scripts_absents(monkeypatch):
    """L'image publique déclare le schéma sans embarquer les scripts."""
    monkeypatch.setattr(serveur, "PROJECT_ROOT", FIXTURES)
    outils = asyncio.run(serveur.create_server().list_tools())
    outil = next(o for o in outils if o.name == "query_sociodem")
    assert "ProfilSociodem" in json.dumps(outil.outputSchema)
    [reponse] = appeler({"action": "list_variables"})
    assert reponse.isError and "script introuvable" in reponse.content[0].text


def test_metriques_comptent_les_echecs():
    """Outil porté (`isError`) et outil non porté (texte « Erreur ») comptent tous deux."""
    def compteur(outil):
        return serveur._tool_calls.labels(tool=outil, status="error", client="unknown")._value.get()

    instance = serveur.create_server()
    for outil, arguments in [("query_sociodem", {"action": "inconnue"}), ("generate_map", {"election_id": "x", "metric": "inconnue"})]:
        avant = compteur(outil)
        asyncio.run(instance.call_tool(outil, arguments))
        assert compteur(outil) == avant + 1, outil


def _calcul_sans_fin(monkeypatch):
    monkeypatch.setattr(qs, "calculer_profil", lambda con, **_: con.execute(REQUETE_SANS_FIN))


def _garde_libre(garde) -> bool:
    if garde.acquire(timeout=2):
        garde.release()
        return True
    return False


def test_calcul_trop_long_interrompu(monkeypatch):
    garde = threading.BoundedSemaphore(1)
    monkeypatch.setattr(serveur, "_concurrency_guard", garde)
    monkeypatch.setattr(serveur, "_CALCUL_DUREE_MAX", 0.3)
    _calcul_sans_fin(monkeypatch)
    debut = time.monotonic()
    [reponse] = appeler({"action": "profile", "commune_code": "13022"})
    assert time.monotonic() - debut < 5
    assert reponse.isError and "délai (0.3 s)" in reponse.content[0].text
    assert _garde_libre(garde)


def test_delai_depasse_entre_deux_requetes(monkeypatch):
    """Le délai tombe pendant du Python : la requête suivante est interrompue quand même."""
    monkeypatch.setattr(serveur, "_CALCUL_DUREE_MAX", 0.1)

    def calcul(con, **_):
        time.sleep(0.4)
        return con.execute(REQUETE_SANS_FIN)

    monkeypatch.setattr(qs, "calculer_profil", calcul)
    [reponse] = appeler({"action": "profile", "commune_code": "13022"})
    assert reponse.isError and "délai" in reponse.content[0].text


def test_appel_annule_libere_la_garde(monkeypatch):
    garde = threading.BoundedSemaphore(1)
    monkeypatch.setattr(serveur, "_concurrency_guard", garde)
    _calcul_sans_fin(monkeypatch)

    async def annuler():
        appel = serveur.create_server().call_tool("query_sociodem", {"action": "profile", "commune_code": "13022"})
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(appel, 0.5)

    asyncio.run(annuler())
    assert _garde_libre(garde)


def test_serveur_sature(monkeypatch):
    garde = threading.BoundedSemaphore(1)
    garde.acquire()
    monkeypatch.setattr(serveur, "_concurrency_guard", garde)
    monkeypatch.setattr(serveur, "_ACQUIRE_TIMEOUT", 0.1)
    [reponse] = appeler({"action": "profile", "commune_code": "13022"})
    assert reponse.isError and "trop de requêtes" in reponse.content[0].text


def test_appels_simultanes_sans_blocage(monkeypatch):
    """Les 8 calculs sont en cours en même temps : aucun ne bloque la boucle."""
    barriere = threading.Barrier(8, timeout=10)
    original = qs.calculer_profil

    def calcul(con, **kw):
        barriere.wait()
        return original(con, **kw)

    monkeypatch.setattr(serveur, "_concurrency_guard", threading.BoundedSemaphore(8))
    monkeypatch.setattr(qs, "calculer_profil", calcul)
    reponses = appeler(*[{"action": "profile", "commune_code": c} for c in ["13022", "69123"] * 4])
    assert [structure(r)["nb_bureaux"] for r in reponses] == [7, 304] * 4
