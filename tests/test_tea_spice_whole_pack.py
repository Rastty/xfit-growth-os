import unittest
from decimal import Decimal
from scripts.xfit_tea_comparison import whole_pack_cost as tea_cost, group_overview as tea_overview
from scripts.xfit_spice_comparison import whole_pack_cost as spice_cost, group_overview as spice_overview

class WholePackTests(unittest.TestCase):
    def test_round_up_same_package_and_residual(self):
        for fn, row, expected in (
            (tea_cost, {"mass":40,"price":Decimal("39.90")}, (3,Decimal("119.70"),20)),
            (tea_cost, {"mass":250,"price":Decimal("180")}, (1,Decimal("180"),150)),
            (spice_cost, {"mass":30,"price":Decimal("25")}, (2,Decimal("50"),10)),
            (spice_cost, {"mass":50,"price":Decimal("30")}, (1,Decimal("30"),0)),
        ):
            self.assertEqual(fn(row), expected)

    def test_best_checkout_can_differ_from_lowest_unit_price(self):
        for render,kind,prefix,rows in (
            (tea_overview,"gunpowder","tea",[
                {"mass":250,"price":Decimal("180"),"unit_price":Decimal("72"),"title":"Larger"},
                {"mass":50,"price":Decimal("45"),"unit_price":Decimal("90"),"title":"Smaller"}]),
            (spice_overview,"pepper_whole","spice",[
                {"mass":250,"price":Decimal("150"),"unit_price":Decimal("60"),"title":"Larger"},
                {"mass":25,"price":Decimal("20"),"unit_price":Decimal("80"),"title":"Smaller"}]),
        ):
            body=render(rows,kind,1)
            self.assertIn('href="#xfit-'+prefix+'-offer-2">Smaller</a>',body)
            self.assertIn('data-xfit-'+prefix+'-checkout-min',body)
