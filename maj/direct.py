#!/usr/bin/env python3
"""Écrit direct.json : les noms d'équipes chez les sources du direct, que la page lit pendant les matchs.

À relancer après avoir changé EQUIPES (maj.py) ou les tables ci-dessous ; test_direct.py le rappelle.
Usage : python3 maj/direct.py
"""
import json

from maj import EQUIPES, NATIONS_HAND, RACINE

# Nom affiché dans l'appli : nom anglais. Les noms identiques dans les deux langues n'y sont pas.
NATIONS = {
    "Afrique du Sud": "South Africa", "Albanie": "Albania", "Algérie": "Algeria", "Allemagne": "Germany", "Andorre": "Andorra",
    "Angleterre": "England", "Arabie saoudite": "Saudi Arabia", "Argentine": "Argentina", "Arménie": "Armenia", "Australie": "Australia",
    "Autriche": "Austria", "Azerbaïdjan": "Azerbaijan", "Bahreïn": "Bahrain", "Belgique": "Belgium", "Biélorussie": "Belarus",
    "Bosnie-Herzégovine": "Bosnia-Herzegovina", "Brésil": "Brazil", "Bulgarie": "Bulgaria", "Cameroun": "Cameroon", "Cap-Vert": "Cape Verde", "Chili": "Chile",
    "Chine": "China", "Chypre": "Cyprus", "Colombie": "Colombia", "Corée du Sud": "South Korea", "Croatie": "Croatia",
    "Danemark": "Denmark", "Écosse": "Scotland", "Égypte": "Egypt", "Espagne": "Spain", "Estonie": "Estonia",
    "États-Unis": "United States", "Finlande": "Finland", "Géorgie": "Georgia", "Grèce": "Greece", "Groenland": "Greenland",
    "Guinée": "Guinea", "Hongrie": "Hungary", "Îles Féroé": "Faroe Islands", "Irlande": "Republic of Ireland",
    "Irlande du Nord": "Northern Ireland", "Islande": "Iceland", "Israël": "Israel", "Italie": "Italy", "Japon": "Japan",
    "Koweït": "Kuwait", "Lettonie": "Latvia", "Lituanie": "Lithuania", "Macédoine du Nord": "North Macedonia", "Malte": "Malta",
    "Maroc": "Morocco", "Mexique": "Mexico", "Moldavie": "Moldova", "Monténégro": "Montenegro", "Norvège": "Norway",
    "Nouvelle-Zélande": "New Zealand", "Pays de Galles": "Wales", "Pays-Bas": "Netherlands", "Pologne": "Poland", "Porto Rico": "Puerto Rico",
    "RD Congo": "DR Congo", "République dominicaine": "Dominican Republic", "Roumanie": "Romania", "Russie": "Russia", "Saint-Marin": "San Marino", "Sénégal": "Senegal", "Serbie": "Serbia",
    "Slovaquie": "Slovakia", "Slovénie": "Slovenia", "Suède": "Sweden", "Suisse": "Switzerland", "Tchéquie": "Czechia",
    "Thaïlande": "Thailand", "Tunisie": "Tunisia", "Turquie": "Türkiye",
}
AUTRES = {"Tchéquie": ["Czech Republic"], "Turquie": ["Turkey"], "États-Unis": ["USA"], "Bosnie-Herzégovine": ["Bosnia and Herzegovina"],
          "Irlande": ["Ireland"]}


def noms():
    nations = {nom: [anglais, *AUTRES.get(nom, [])] for nom, anglais in NATIONS.items()}
    return {"rugby": {n: a for n, a in EQUIPES["rugby"].items() if a}, "football": {**nations, **{n: a for n, a in EQUIPES["football"].items() if a}},
            "handball": {n: a for n, a in nations.items() if n in NATIONS_HAND.values()}, "volley": nations}


def texte():
    return json.dumps(noms(), ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    (RACINE / "direct.json").write_text(texte(), encoding="utf-8")
