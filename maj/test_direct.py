import unittest

from direct import NATIONS, texte
from maj import NATIONS_HAND, RACINE


class Direct(unittest.TestCase):
    def test_fichier_a_jour(self):
        self.assertEqual((RACINE / "direct.json").read_text(encoding="utf-8"), texte(), "relancer python3 maj/direct.py")

    def test_toutes_les_nations_du_hand(self):
        # Mêmes noms en français et en anglais : pas de traduction à donner.
        pareils = {"Angola", "Congo", "Cuba", "France", "Iran", "Kazakhstan", "Paraguay", "Portugal", "Qatar", "Uruguay"}
        self.assertEqual(set(NATIONS_HAND.values()) - set(NATIONS), pareils)


if __name__ == "__main__":
    unittest.main()
