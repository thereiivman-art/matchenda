#!/usr/bin/env python3
"""Écrit etat.json : ce qui demande un coup d'œil, lu par la page Réglages et par le service de notifications.

- pannes : {source: date de début}, réunies depuis les fichiers que chaque script tient déjà ;
- saisons : {"sport::compétition": date du dernier match}, pour les compétitions de maj.COMPETITIONS dont le dernier
  match connu date de plus d'un mois : la saison suivante est à régler dans le script (saison, journées).

Le fichier ne change que si l'état change : pas de commit à chaque passage.

Usage : python3 maj/etat.py [--essai]
"""
import json
import sys
from datetime import datetime, timedelta

import maj

FICHIER = maj.RACINE / "etat.json"
SOURCES = ("maj/rapport.json", "classements.json", "fiches.json", "combattants.json", "effectifs.json")
REPOS = 30  # jours sans match avant de signaler une saison à renouveler


def pannes(fichiers):
    """{source: date} ; la même source en panne dans deux fichiers garde la date la plus ancienne."""
    toutes = {}
    for contenu in fichiers:
        for nom, depuis in (contenu.get("pannes") or {}).items():
            toutes[nom] = min(depuis, toutes.get(nom, depuis))
    return dict(sorted(toutes.items()))


def saisons(evenements, competitions, aujourdhui):
    """{"sport::compétition": date de son dernier match}, quand il n'y a plus rien depuis REPOS jours."""
    finies = {}
    for comp in competitions:
        siens = [e for e in evenements if e["competition"] == comp]
        dernier = max((e["date"] for e in siens), default="")
        if siens and dernier < (aujourdhui - timedelta(days=REPOS)).isoformat():
            finies[f'{siens[0]["sport"]}::{comp}'] = dernier
    return dict(sorted(finies.items()))


def main():
    fichiers = []
    for chemin in SOURCES:
        try:
            fichiers.append(json.loads((maj.RACINE / chemin).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass  # fichier pas encore créé
    evenements = json.loads(maj.EVENTS.read_text(encoding="utf-8"))["events"]
    etat = {"pannes": pannes(fichiers), "saisons": saisons(evenements, maj.COMPETITIONS, datetime.now(maj.PARIS).date())}
    maj.ecrit(FICHIER, json.dumps(etat, ensure_ascii=False, indent=1) + "\n", "--essai" in sys.argv)
    print(etat)


if __name__ == "__main__":
    main()
