import unittest

import pandas as pd

from geography import build_geographic_hierarchy, classify_region


class GeographyTests(unittest.TestCase):
    def test_classifies_2002_macroregions_and_administrative_districts(self):
        self.assertEqual(classify_region("Централна Србија"), "Macroregion")
        self.assertEqual(classify_region("Војводина"), "Macroregion")
        self.assertEqual(classify_region("Косово и Метохија"), "Macroregion")
        self.assertEqual(classify_region("Kosovo and Metohija"), "Macroregion")
        self.assertEqual(classify_region("Јужнобанатски управни округ"), "District")

    def test_builds_parent_hierarchy_and_leaves_absent_kosovo_uninvented(self):
        regions = [
            "Република Србија",
            "Централна Србија",
            "Шумадијски управни округ",
            "Крагујевац",
            "Војводина",
            "Јужнобанатски управни округ",
            "Панчево",
        ]

        levels, hierarchy = build_geographic_hierarchy(regions)

        self.assertEqual(
            levels,
            [
                "Serbia",
                "Macroregion",
                "District",
                "Municipality",
                "Macroregion",
                "District",
                "Municipality",
            ],
        )
        self.assertEqual(hierarchy.loc[3, "Macroregion"], "Централна Србија")
        self.assertEqual(hierarchy.loc[3, "District"], "Шумадијски управни округ")
        self.assertEqual(hierarchy.loc[6, "Macroregion"], "Војводина")
        self.assertEqual(hierarchy.loc[6, "District"], "Јужнобанатски управни округ")
        self.assertTrue(pd.isna(hierarchy.loc[6, "Oblast"]))
        self.assertNotIn("Косово и Метохија", hierarchy["Macroregion"].tolist())


if __name__ == "__main__":
    unittest.main()
