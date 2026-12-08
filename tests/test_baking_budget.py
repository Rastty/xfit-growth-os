import unittest
from decimal import Decimal
from scripts.xfit_sweetener_comparison import whole_pack_cost, group_overview
from scripts.xfit_beginner_baking_budget_hub import ORIGINAL_NAV, NEW_NAV, V2_NAV, LABELS, revised, public_complete
from scripts.wp_publish import editorial_links, PublishError

class BakingBudgetTests(unittest.TestCase):
    def test_exact_checkout(self):
        self.assertEqual(whole_pack_cost({"mass":300,"price":Decimal("89.90")}), (2,Decimal("179.80"),100))
        body=group_overview([
            {"mass":1000,"price":Decimal("180"),"unit_price":Decimal("18"),"title":"Larger"},
            {"mass":250,"price":Decimal("55"),"unit_price":Decimal("22"),"title":"Smaller"}
        ],"erythritol",1)
        self.assertIn('href="#xfit-sweetener-offer-2">Smaller</a>',body)
        self.assertIn('110,00 Kč',body)
        self.assertIn('nikoli stejnou sladivost',body)

    def test_exact_hub_update(self):
        original="<p>Unchanged source.</p>"+V2_NAV+ORIGINAL_NAV+"<p>Unchanged ending.</p>"
        new=revised(original)
        self.assertEqual(new.replace(NEW_NAV,ORIGINAL_NAV,1),original)
        self.assertEqual(editorial_links(new),editorial_links(original))
        self.assertTrue(public_complete(new))
        self.assertEqual(revised(new),new)
        for old,label in LABELS:
            self.assertEqual(new.count(label),1)
            with self.assertRaises(PublishError):
                revised(original.replace(old,"Different description"))
