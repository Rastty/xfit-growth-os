import unittest
from datetime import datetime, timezone
from scripts.xfit_carbohydrate_refresh import splice, segments, END
from scripts.xfit_carbohydrate_comparison import build_document
from scripts.wp_publish import MARKER, PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class CarbohydrateRefreshTests(unittest.TestCase):
    def test_only_owned_generated_regions_change(self):
        fetched_at = datetime.now(timezone.utc).isoformat()
        def doc(price):
            data=catalog(item(1,"Maltodextrin 1 kg",price,category="Jednoduché / Rychlé sacharidy"),
                         item(2,"Dextróza 500 g",100,category="Jednoduché / Rychlé sacharidy"))
            data["fetched_at_utc"]=fetched_at
            return build_document(data,BASE,SAMPLE)["content"]
        old=MARKER+"\n"+doc(160)
        old=old.replace("Průvodce je určen dospělým","Tento průvodce je určen dospělým")
        updated=splice(old,doc(180))
        self.assertIn("180,00 Kč",updated)
        self.assertEqual(updated[updated.index(END):],old[old.index(END):])
        self.assertEqual(len(segments(updated)),3)
        self.assertEqual(splice(updated,doc(180)),updated)
        with self.assertRaises(PublishError):
            splice(old.replace(END,END+END),doc(180))
