"""Exécution d'un calcul DuckDB dans le processus du serveur, sans sous-processus.

Reprend ce que le sous-processus apportait :
- un délai qui arrête vraiment la requête (`interrupt`) et rend la place dans la garde ;
- une connexion par appel, fermée à la fin : rien n'est partagé entre deux appels.

Le calcul tourne dans un thread. Un outil synchrone bloquerait la boucle asyncio, donc
tous les autres clients, pendant toute sa durée (mesuré : 8 appels se suivaient).
"""

import threading
from collections.abc import Callable
from functools import partial
from typing import TypeVar

import anyio
import duckdb

T = TypeVar("T")

# Une interruption envoyée entre deux requêtes est sans effet sur la suivante : on la répète.
_INTERVALLE_INTERRUPTION = 0.05


class ErreurOutil(Exception):
    """Échec d'un outil. Le message est rendu tel quel au client, avec `isError`."""


def _calculer(
    ouvrir: Callable[[], duckdb.DuckDBPyConnection],
    calcul: Callable[[duckdb.DuckDBPyConnection], T],
    garde: threading.Semaphore,
    attente_max: float,
    duree_max: float,
    message_occupe: str,
    arret: threading.Event,
) -> T:
    if not garde.acquire(timeout=attente_max):
        raise ErreurOutil(message_occupe)
    try:
        if arret.is_set():
            raise ErreurOutil("Erreur : appel annulé.")
        con = ouvrir()
        fini = threading.Event()

        def surveiller() -> None:
            arret.wait(duree_max)
            while not fini.is_set():
                con.interrupt()
                fini.wait(_INTERVALLE_INTERRUPTION)

        surveillant = threading.Thread(target=surveiller, daemon=True)
        surveillant.start()
        try:
            return calcul(con)
        except duckdb.InterruptException as e:
            raise ErreurOutil(
                f"Erreur : le calcul a dépassé le délai ({duree_max:g} s) et a été interrompu."
            ) from e
        finally:
            fini.set()
            arret.set()
            surveillant.join()  # avant close() : interrupt() exige une connexion ouverte
            con.close()
    finally:
        garde.release()


async def executer_calcul(
    ouvrir: Callable[[], duckdb.DuckDBPyConnection],
    calcul: Callable[[duckdb.DuckDBPyConnection], T],
    *,
    garde: threading.Semaphore,
    attente_max: float,
    duree_max: float,
    message_occupe: str,
) -> T:
    """Exécute `calcul(connexion)` dans un thread, sous garde de concurrence et délai.

    Si le client annule l'appel, la requête en cours est interrompue elle aussi.
    """
    arret = threading.Event()
    try:
        return await anyio.to_thread.run_sync(
            partial(_calculer, ouvrir, calcul, garde, attente_max, duree_max, message_occupe, arret),
            abandon_on_cancel=True,
        )
    finally:
        arret.set()
