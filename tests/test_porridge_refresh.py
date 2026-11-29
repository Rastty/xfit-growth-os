import unittest
from datetime import datetime, timezone
from scripts.xfit_porridge_comparison import build_document
from scripts.xfit_porridge_refresh import splice, segments
from scripts.wp_publish import MARKER, PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class PorridgeRefreshTests(unittest.TestCase):
    def test_change_only_generated_sections(self):
        def row(i,title,price):
            return item(i,title,price,category="Snídaňové kaše")
        rice=row(1,"Instantní rýžová kaše 1 kg",160)
        oat=row(2,"Ovesné vločky 500 g",70)
        corn=row(3,"Instantní kukuřičná kaše 500 g",120)
        old=MARKER+"\n"+build_document(dict(catalog(rice,oat),fetched_at_utc=datetime.now(timezone.utc).isoformat()),BASE,SAMPLE)["content"]
        extra="<p>Ruční redakční doplnění zůstane beze změny.</p>"
        old=old.replace("<h2>Jak vzniká srovnání</h2>",extra+"<h2>Jak vzniká srovnání</h2>")
        new=build_document(dict(catalog(rice,corn),fetched_at_utc=datetime.now(timezone.utc).isoformat()),BASE,SAMPLE)["content"]
        result=splice(old,new)
        self.assertIn(extra,result)
        self.assertNotIn('id="xfit-porridge-oat"',result)
        self.assertIn('id="xfit-porridge-corn"',result)
        def editorial_only(body):
            for a,b in reversed(segments(body)):
                body=body[:a]+body[b:]
            return body
        self.assertEqual(editorial_only(old),editorial_only(result))
        with self.assertRaises(PublishError):
            splice(old.replace(MARKER,""),new)
