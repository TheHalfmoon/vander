import unittest

from economics.optimize import CONFIG, KEEP, evaluate, floor_sales, pack, report


class Economics(unittest.TestCase):
    def test_support(self):
        from economics.support import sensitivity
        rows = list(sensitivity())
        self.assertEqual(len(rows), 24)
        for row in rows:
            threshold = row["automation_break_even_accounts"]
            saved = row["minutes"] * 55 * row["saved_pct"]
            if saved:
                self.assertGreaterEqual(threshold * saved, 500 * 6000)
                self.assertLess((threshold - 1) * saved, 500 * 6000)
            else:
                self.assertIsNone(threshold)
        self.assertEqual([row["margin_bp"] for row in rows if row["saved_pct"] == 50],
                         [5671, 4752, 1073, 5708, 4326, -1202])
        with self.assertRaises(ValueError):
            list(sensitivity(dict(CONFIG, automation=dict(CONFIG["automation"], saved_pct=[101]))))

    def test_capacity(self):
        for basis, count in [('physical',5), ('threads',13)]:
            self.assertEqual(pack(basis, CONFIG['shapes'], [0,1,0])[0], count)
        for mix in ([0,0,0], [-1,1,0], [100,0,0], [1]):
            with self.assertRaises(ValueError):
                pack('physical', CONFIG['shapes'], mix)

    def test_minimum_after_rounding(self):
        for cost in [1, 160000000, 424000000]:
            for target in (0, 3000):
                sales = floor_sales(cost, target)
                def clears(amount):
                    return (int(amount*KEEP)-cost)*10000 >= target*amount
                self.assertTrue(clears(sales))
                self.assertFalse(clears(sales-1))

    def test_hosted(self):
        lab, sleep, downside = [evaluate(c,'physical',[0,1,0],'shadow')
                                for c in CONFIG['cases']]
        self.assertEqual(lab['sales_u'], 22250*lab['successes'])
        self.assertGreater(sleep['successes'], lab['successes'])
        self.assertLess(downside['margin_bp'], sleep['margin_bp'])
        with self.assertRaises(ValueError):
            evaluate(dict(CONFIG['cases'][0], failed=100),'physical',[0,1,0],'shadow')

    def test_frontier(self):
        result = report()
        self.assertEqual(len(result['scenarios']), 48)
        self.assertEqual(max(r['margin_bp'] for r in result['scenarios']
                             if r['basis']=='physical'), 2379)
        byoc, license, escalated = result['contracts']
        self.assertGreater(byoc['margin_bp'], 3000)
        self.assertGreater(license['margin_bp'], 3000)
        self.assertLess(escalated['margin_bp'], 0)

    def test_rate_context(self):
        from economics.prices import SOURCES,BASIS,matches_reference
        for vendor,(url,*rates) in SOURCES.items():
            tier,region,*units=BASIS[vendor]
            lines=list(zip(units,rates,strict=True))
            args=[vendor,url,tier,region,'USD',lines]
            self.assertTrue(matches_reference(*args))
            for i in range(1,6):
                bad=args.copy()
                bad[i]='other' if i!=5 else [('other',rates[0])]+lines[1:]
                self.assertFalse(matches_reference(*bad))
