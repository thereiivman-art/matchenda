"""Tests hors ligne : python3 -m unittest discover maj"""
import unittest
from datetime import date

import etat


class Etat(unittest.TestCase):
    def test_pannes_reunies(self):
        self.assertEqual(etat.pannes([{"pannes": {"MotoGP": "2027-01-03"}}, {"pannes": {"MotoGP": "2027-01-01", "ESPN": "2027-01-02"}}, {}]),
                         {"ESPN": "2027-01-02", "MotoGP": "2027-01-01"})

    def test_saison_a_renouveler(self):
        evenements = [{"sport": "rugby", "competition": "top14", "date": "2027-06-26"}, {"sport": "rugby", "competition": "six-nations", "date": "2027-03-13"},
                      {"sport": "rugby", "competition": "nations", "date": "2026-11-29"}]
        reglages = {"top14": {"nom": "Top 14"}, "six-nations": {}, "champcup": {}}
        # Un mois sans match : à renouveler. Une compétition que le script ne suit pas ne compte pas.
        self.assertEqual(etat.saisons(evenements, reglages, date(2027, 7, 20)), {"rugby::six-nations": "2027-03-13"})
        self.assertEqual(etat.saisons(evenements, reglages, date(2027, 8, 1)), {"rugby::six-nations": "2027-03-13", "rugby::top14": "2027-06-26"})


if __name__ == "__main__":
    unittest.main()
