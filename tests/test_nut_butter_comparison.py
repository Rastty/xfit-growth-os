import unittest
from scripts.xfit_nut_butter_comparison import nut_butter_kind, shortlist, build_document, displayed_rows, whole_pack_cost
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class NutButterTests(unittest.TestCase):
    def test_exact_mass_and_group_comparison(self):
        def row(i,title,price,category="Zdravá másla"):
            return item(i,title,price,category=category)
        a=row(1,"Arašídové máslo 500 g",150)
        b=row(2,"Arašídové máslo 250 g",100)
        c=row(3,"Mandlové máslo 200 g",180)
        bad=row(4,"Arašídové máslo bez hmotnosti",5)
        self.assertIsNone(nut_butter_kind(row(5,"Arašídové máslo",5,"Proteiny")))
        groups=shortlist(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual([x["id"] for x in groups["peanut"]],["1","2"])
        self.assertEqual(str(groups["peanut"][0]["unit_price"]),"30.00")
        doc=build_document(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual(doc["content"].count('class="xfit-product-card"'),3)
        self.assertIn("za 100 g výrobku",doc["content"])
        self.assertNotIn("bez hmotnosti",doc["content"])
        with self.assertRaises(PublishError):
            build_document(catalog(a,bad),BASE,SAMPLE)

    def test_upfront_price_survives_unit_price_shortlist(self):
        rows = [{"id":str(i),"price":p,"unit_price":u,"mass":100*p//u} for i,p,u in [(1,300,30),(2,350,35),(3,400,40),(4,80,80)]]
        self.assertEqual([r["id"] for r in displayed_rows(rows)],["1","2","4"])
        self.assertEqual(displayed_rows([]),[])

    def test_three_distinct_minima_survive_selection(self):
        rows = [
            {"id":"1","price":300,"unit_price":30,"mass":1000},
            {"id":"2","price":180,"unit_price":45,"mass":400},
            {"id":"3","price":160,"unit_price":53,"mass":300},
            {"id":"4","price":65,"unit_price":65,"mass":100},
        ]
        self.assertEqual([r["id"] for r in displayed_rows(rows)],["1","3","4"])
        self.assertEqual(whole_pack_cost({"mass":250,"price":90}),(2,180,200))
        self.assertEqual(whole_pack_cost({"mass":300,"price":120}),(1,120,0))
