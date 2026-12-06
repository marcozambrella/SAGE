"""File di configurazione locale del programma di casa, nel formato ConfigurazioneCasa dei contratti.

Contiene le sorgenti delle telecamere e le zone: resta sul PC di casa e non va mai online (D21). Per le case dei
clienti (Marco, 06/12) il file lo crea la web app nel browser e le zone stanno in un file a parte (zone.json, disegnate
con casa.zone_a_clic), così scaricare di nuovo il file delle telecamere non le cancella.
"""

import datetime
from pathlib import Path

from pydantic import TypeAdapter

from contratti.configurazione import ConfigurazioneCasa, FasciaOraria, Zona

# zone.json: per ogni id di telecamera le sue zone
LETTORE_ZONE = TypeAdapter(dict[str, list[Zona]])


def leggi_configurazione(percorso: str) -> ConfigurazioneCasa:
    testo = Path(percorso).read_text(encoding="utf-8")
    return ConfigurazioneCasa.model_validate_json(testo)


def leggi_zone(percorso: str) -> dict[str, list[Zona]]:
    """Le zone di zone.json; vuoto se il file non c'è ancora."""
    if not Path(percorso).exists():
        return {}
    return LETTORE_ZONE.validate_json(Path(percorso).read_text(encoding="utf-8"))


def salva_zone(percorso: str, zone: dict[str, list[Zona]]) -> None:
    Path(percorso).write_text(LETTORE_ZONE.dump_json(zone, indent=2).decode(), encoding="utf-8")


def aggiungi_zone(configurazione: ConfigurazioneCasa, percorso: str) -> None:
    """Le zone di zone.json vanno alle loro telecamere e vincono su quelle scritte nella configurazione."""
    zone = leggi_zone(percorso)
    for telecamera in configurazione.telecamere:
        if telecamera.id in zone:
            telecamera.zone = zone[telecamera.id]


def ora_del_testo(testo: str) -> datetime.time:
    """"HH:MM" → orario."""
    ore = int(testo[0:2])
    minuti = int(testo[3:5])
    return datetime.time(ore, minuti)


def dentro_fascia(ora: datetime.datetime, fascia: FasciaOraria) -> bool:
    """True se l'ora locale della casa è nella fascia [dalle, alle). Se alle < dalle la fascia passa la mezzanotte."""
    orario = ora.time()
    dalle = ora_del_testo(fascia.dalle)
    alle = ora_del_testo(fascia.alle)
    if dalle <= alle:
        return dalle <= orario < alle
    return orario >= dalle or orario < alle
