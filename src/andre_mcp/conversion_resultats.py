"""Convertit les résultats agrégés de data.gouv.fr vers le format attendu par André.

Le jeu « Données des élections agrégées » a changé de structure en janvier 2026 :
colonnes renommées (`exprimes`, `code_bv`…), code commune complet, identifiants
d'outre-mer en code INSEE (`97101_0001` au lieu de `ZA101_0001`). Toute la base
(vues, table REU, sociodémographie, cantons) repose sur l'ancien format : on convertit
au téléchargement plutôt que de toucher à tout le reste.

Une copie identique vit dans andre-mcp/src/andre_mcp/ (paquet publié seul) ;
test_conversion_resultats.py vérifie qu'elles ne divergent pas.
"""

from pathlib import Path

import duckdb

# Nouveau nom → ancien nom. None : colonne calculée plus bas.
COLONNES_COMMUNES = {
    "id_election": "id_election",
    "id_brut_miom": None,
    "code_departement": None,
    "code_commune": None,
    "code_bv": "Code du b.vote",
}
COLONNES = {
    "general": {
        **COLONNES_COMMUNES,
        "libelle_departement": "Libellé du département",
        "libelle_commune": "Libellé de la commune",
        "inscrits": "Inscrits",
        "abstentions": "Abstentions",
        "ratio_abstentions_inscrits": "% Abs/Ins",
        "votants": "Votants",
        "ratio_votants_inscrits": "% Vot/Ins",
        "blancs": "Blancs",
        "ratio_blancs_inscrits": "% Blancs/Ins",
        "ratio_blancs_votants": "% Blancs/Vot",
        "nuls": "Nuls",
        "ratio_nuls_inscrits": "% Nuls/Ins",
        "ratio_nuls_votants": "% Nuls/Vot",
        "exprimes": "Exprimés",
        "ratio_exprimes_inscrits": "% Exp/Ins",
        "ratio_exprimes_votants": "% Exp/Vot",
        "code_canton": "Code du canton",
        "libelle_canton": "Libellé du canton",
        "code_circonscription": "Code de la circonscription",
        "libelle_circonscription": "Libellé de la circonscription",
    },
    "candidats": {
        **COLONNES_COMMUNES,
        "no_panneau": "N°Panneau",
        "voix": "Voix",
        "ratio_voix_inscrits": "% Voix/Ins",
        "ratio_voix_exprimes": "% Voix/Exp",
        "nuance": "Nuance",
        "sexe": "Sexe",
        "nom": "Nom",
        "prenom": "Prénom",
        "liste": "Liste",
        "libelle_abrege_liste": "Libellé Abrégé Liste",
        "libelle_etendu_liste": "Libellé Etendu Liste",
        "nom_tete_liste": "Nom Tête de Liste",
        "binome": "Binôme",
    },
}

# Noms de listes aux européennes 2019, désormais publiés en majuscules : André en tire
# la famille politique, à la casse près (EURO_2019_LISTE_MAPPING, enrich_nuances.py).
LISTES_2019 = [
    "Alliance Jaune",
    "Allons Enfants",
    "Debout La France",
    "Décroissance 2019",
    "Démocratie Représentative",
    "Ensemble Patriotes",
    "Ensemble Pour Le Frexit",
    "Envie D'Europe",
    "Esperanto",
    "Europe Au Service Peuples",
    "Europe Écologie",
    "Initiative Citoyenne",
    "La France Insoumise",
    "La Ligne Claire",
    "Les Européens",
    "Les Oublies De L'Europe",
    "Liste Citoyenne",
    "Liste De La Reconquête",
    "Lutte Ouvrière",
    "Neutre Et Actif",
    "Pace",
    "Parti Animaliste",
    "Parti Fed. Européen",
    "Parti Pirate",
    "Pour L'Europe Des Gens",
    "Prenez Le Pouvoir",
    "Renaissance",
    "Révolutionnaire",
    "Udlef",
    "Une France Royale",
    "Union Droite-Centre",
    "Urgence Écologie",
    "À Voix Égales",
    "Évolution Citoyenne",
]
_LISTES_2019 = ", ".join("'" + n.replace("'", "''") + "'" for n in LISTES_2019)

# Législatives 2024 : le premier tour est publié avec ZA pour les bureaux et 971 pour les
# candidats. On garde les codes INSEE, comme en 2026 et dans le CSV des circonscriptions.
_LEGI_2024 = "id_election LIKE '2024_legi%'"
_DEPARTEMENT = f"""CASE WHEN {_LEGI_2024} THEN CASE code_departement
    WHEN 'ZA' THEN '971' WHEN 'ZB' THEN '972' WHEN 'ZC' THEN '973' WHEN 'ZD' THEN '974'
    WHEN 'ZS' THEN '975' WHEN 'ZM' THEN '976' WHEN 'ZW' THEN '986' WHEN 'ZP' THEN '987'
    WHEN 'ZN' THEN '988' ELSE code_departement END ELSE code_departement END"""

# Code commune sans son département. Outre-mer : 97101 → 101, 98601 → 001.
# À partir de 2026, le ministère emploie les codes INSEE partout.
_OUTRE_MER = ("(regexp_matches(code_departement, '^(Z[A-Y]|9[78][0-9])$') "
              f"AND id_election < '2026' AND NOT {_LEGI_2024})")
_COMMUNE = f"""CASE
    WHEN {_OUTRE_MER} AND code_commune LIKE '97%' THEN substr(code_commune, 3)
    WHEN {_OUTRE_MER} AND code_commune LIKE '98%' THEN '0' || substr(code_commune, 4)
    ELSE substr(code_commune, length({_DEPARTEMENT}) + 1) END"""


def convertir_resultats(source: Path, cible: Path, table: str, sans_muni_2026: bool = True) -> None:
    """Écrit `cible`, à l'ancien format, depuis le Parquet publié `source`.

    Args:
        table: "general" ou "candidats".
        sans_muni_2026: écarte les municipales 2026, qu'André lit dans les fichiers
            muni_2026_* (ils ont en plus les conseils d'arrondissement).

    Raises:
        ValueError: colonnes attendues absentes. `cible` n'est alors pas touchée.
    """
    colonnes = COLONNES[table]
    con = duckdb.connect()
    try:
        presentes = {r[0] for r in con.execute(
            "SELECT name FROM parquet_schema(?)", [str(source)]).fetchall()}
        absentes = [c for c in colonnes if c not in presentes]
        if absentes:
            raise ValueError(f"format inattendu, colonnes absentes : {', '.join(absentes)}")

        selection = [f'"{ancien}"' if nouveau == ancien else f'{nouveau} AS "{ancien}"'
                     for nouveau, ancien in colonnes.items() if ancien]
        if table == "candidats":
            remplacements = {
                # Seul scrutin codé M/F au lieu de H/F
                "sexe ": f"CASE WHEN {_LEGI_2024} AND sexe = 'M' THEN 'H' ELSE sexe END AS \"Sexe\"",
                "libelle_abrege_liste ": f"""CASE WHEN id_election LIKE '2019_euro%' THEN COALESCE(
                    list_filter([{_LISTES_2019}], lambda n: upper(n) = upper(libelle_abrege_liste))[1],
                    libelle_abrege_liste) ELSE libelle_abrege_liste END AS "Libellé Abrégé Liste\"""",
            }
            selection = [next((r for debut, r in remplacements.items() if s.startswith(debut)), s)
                         for s in selection]
        filtre = "WHERE id_election NOT LIKE '2026_muni%'" if sans_muni_2026 else ""
        provisoire = cible.with_name(cible.name + ".tmp")
        source_sql, provisoire_sql = (str(p).replace("'", "''") for p in (source, provisoire))
        con.execute(f"""
            COPY (
                SELECT {', '.join(selection)},
                       {_DEPARTEMENT} AS "Code du département",
                       _commune AS "Code de la commune",
                       CASE WHEN {_OUTRE_MER} THEN code_departement || _commune || '_' || code_bv
                            ELSE id_brut_miom END AS id_brut_miom
                FROM (SELECT *, {_COMMUNE} AS _commune FROM read_parquet('{source_sql}') {filtre})
            ) TO '{provisoire_sql}' (FORMAT parquet, COMPRESSION zstd)
        """)
        provisoire.replace(cible)
    finally:
        con.close()
