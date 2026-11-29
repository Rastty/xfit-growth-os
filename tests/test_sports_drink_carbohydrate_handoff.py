import unittest
from scripts.xfit_sports_drink_carbohydrate_handoff import BLOCK, TARGET, DRINKWARE, ANCHOR
from scripts.wp_publish import editorial_links
class SportsDrinkHandoffTests(unittest.TestCase):
    def test_exact_routes_and_anchor(self):
        self.assertEqual(editorial_links(BLOCK),[TARGET,DRINKWARE])
        self.assertEqual(len(list(ANCHOR.finditer("<h2>6. Další krok: porovnejte dvě konkrétní etikety</h2>"))),1)
        self.assertEqual(BLOCK.count("30 g za 30 Kč"),2)
