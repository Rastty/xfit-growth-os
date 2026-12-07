import unittest
from scripts.xfit_beginner_budget_hub import V2_NAV, ORIGINAL_NAV, NEW_NAV, LABELS, revised, public_complete
from scripts.wp_publish import PublishError, editorial_links

class BudgetHubTests(unittest.TestCase):
    def test_exact_replacement_and_links(self):
        before="<p>Original.</p>\n"+V2_NAV+ORIGINAL_NAV+"<h2>Other material</h2>"
        after=revised(before)
        self.assertEqual(after.replace(NEW_NAV,ORIGINAL_NAV,1),before)
        self.assertEqual(editorial_links(after),editorial_links(before))
        self.assertTrue(public_complete(after))
        self.assertEqual(revised(after),after)
        for old,new in LABELS:
            self.assertIn(new,after)
            self.assertNotIn(old,after)
        with self.assertRaises(PublishError):
            revised(before.replace("Fitness jídlo, snídaně a svačiny","Changed"))
