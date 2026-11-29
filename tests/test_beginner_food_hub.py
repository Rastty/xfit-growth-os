import unittest
from scripts.xfit_beginner_food_hub import V2_NAV, ORIGINAL_NAV, NEW_NAV, NEW_ROUTES, ROUTES, revised, public_complete
from scripts.wp_publish import PublishError, editorial_links

class FoodHubTests(unittest.TestCase):
    def test_exact_prior_source_and_new_paths(self):
        before="<p>Original.</p>\n"+V2_NAV+ORIGINAL_NAV+"<h2>Other material</h2>"
        after=revised(before)
        self.assertEqual(after.replace(NEW_NAV,ORIGINAL_NAV,1),before)
        self.assertTrue(public_complete(after))
        self.assertEqual(revised(after),after)
        self.assertEqual(tuple(editorial_links(NEW_NAV)),ROUTES)
        for link in NEW_ROUTES:
            self.assertEqual(NEW_NAV.count(link),1)
        with self.assertRaises(PublishError):
            revised(before.replace("Jídlo, oblečení a praktické pomůcky","Changed"))
