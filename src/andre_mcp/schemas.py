"""Schémas de sortie des outils MCP (`outputSchema` et `structuredContent`).

Ils vivent dans le paquet, et non à côté des calculs, parce que le serveur les déclare au
démarrage, y compris dans l'image publique qui n'embarque pas les scripts du monorepo.
Un champ inattendu est refusé : un avertissement ajouté au calcul ne peut pas se perdre.
"""

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict


def _sans_nan(valeur: Any) -> Any:
    """NaN n'existe pas en JSON : une donnée absente devient null."""
    return None if isinstance(valeur, float) and math.isnan(valeur) else valeur


Nombre = Annotated[float | None, BeforeValidator(_sans_nan)]


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VariableSociodem(_Schema):
    nom: str
    description: str
    categorie: Literal["indices", "pourcentages", "population", "revenus"]


class VariablesSociodem(_Schema):
    action: Literal["list_variables"] = "list_variables"
    variables: list[VariableSociodem]


class ProfilSociodem(_Schema):
    action: Literal["profile"] = "profile"
    territoire: str
    commune_code: str
    nb_bureaux: int
    valeurs: dict[str, Nombre] | None  # None : aucun bureau trouvé, voir `note`
    note: str | None = None
    source: str


class IndicesBureau(_Schema):
    id_brut_miom: str
    code_commune: str
    indice_vieillissement: Nombre
    indice_bourgeoisie: Nombre
    indice_precarite: Nombre
    indice_cosmopolitisme: Nombre
    taux_chomage: Nombre
    pct_cadres: Nombre
    pct_ouvriers: Nombre
    pct_diplomes_sup: Nombre
    pct_proprietaires: Nombre
    pct_locataires_hlm: Nombre
    pop_estimee: Nombre


class IndicesSociodem(_Schema):
    action: Literal["indices"] = "indices"
    commune_code: str
    bureaux: list[IndicesBureau]
    note: str | None = None
    source: str


class BureauClasse(_Schema):
    id_brut_miom: str
    code_commune: str
    valeur: Nombre
    pop_estimee: Nombre


class ClassementSociodem(_Schema):
    action: Literal["rank"] = "rank"
    variable: str
    commune_code: str
    ordre: Literal["asc", "desc"]
    limite: int
    bureaux: list[BureauClasse]
    note: str | None = None
    source: str


class TerritoireCompare(_Schema):
    territoire: str
    nb_bureaux: int
    valeurs: dict[str, Nombre]


class ComparaisonSociodem(_Schema):
    action: Literal["compare"] = "compare"
    territoires: list[TerritoireCompare]
    source: str


ResultatSociodem = (
    VariablesSociodem | ProfilSociodem | IndicesSociodem | ClassementSociodem | ComparaisonSociodem
)
