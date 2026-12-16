import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from app import (
    AREA_KEY_COL,
    BUNDLED_DATASETS,
    OTHER_YEAR,
    YEAR_COL,
    add_geographic_hierarchy_aggregates,
    filter_geographies,
    get_bundled_data_files,
    load_uploaded_file,
)


class UploadLoadingTests(unittest.TestCase):
    def test_legacy_upload_keeps_macroregions_with_default_layout_settings(self):
        for year, vojvodina_heading in (
            (1981, "САП Војводина"),
            (1991, "Аутономна покрајина Војводина"),
        ):
            central_serbia_heading = (
                "СР Србија-терит.СР ван САП"
                if year == 1981
                else "Централна Србија"
            )
            source_rows = [
                ["Географска јединица", "Срби", "Албанци", "Бугари"],
                [central_serbia_heading, None, None, None],
                ["Београд", 100, 10, 5],
                [vojvodina_heading, None, None, None],
                ["Нови Сад", 200, 20, 10],
                [
                    "САП Косово и Метохија" if year == 1981 else "Косово и Метохија",
                    None,
                    None,
                    None,
                ],
                ["Приштина", 50, 20, 5],
            ]
            workbook = io.BytesIO()
            pd.DataFrame(source_rows).to_excel(
                workbook, index=False, header=False, engine="openpyxl"
            )
            uploaded_file = SimpleNamespace(
                name=f"popis-{year}.xlsx",
                getvalue=lambda content=workbook.getvalue(): content,
            )

            data, value_cols, _ = load_uploaded_file(
                uploaded_file, year, 14, 1, 4, 3
            )
            result = add_geographic_hierarchy_aggregates(data)
            macroregions = filter_geographies(
                result, selected_levels=["Macroregion"]
            ).set_index("Регион")["Срби"]

            self.assertEqual(value_cols, ["Срби", "Албанци", "Бугари"])
            self.assertEqual(macroregions["Централна Србија"], 100)
            self.assertEqual(macroregions["Војводина"], 200)
            self.assertEqual(macroregions["Косово и Метохија"], 50)

    def test_pdf_upload_uses_pdf_loader_and_adds_census_metadata(self):
        uploaded_file = SimpleNamespace(
            name="popis-2002.pdf",
            getvalue=lambda: b"pdf",
        )
        parsed = pd.DataFrame(
            {"Регион": ["Град Београд", "Барајево"], "Срби": [100, 10]}
        )

        with patch(
            "app.load_pdf_and_clean",
            return_value=(parsed, ["Срби"], True),
        ) as pdf_loader, patch("app.load_and_clean") as excel_loader:
            data, value_cols, overview_unavailable = load_uploaded_file(
                uploaded_file, 2002, 14, 1, 4, 3
            )

        pdf_loader.assert_called_once_with(b"pdf", 14, 2002)
        excel_loader.assert_not_called()
        self.assertEqual(value_cols, ["Срби"])
        self.assertTrue(overview_unavailable)
        self.assertEqual(data[YEAR_COL].tolist(), [2002, 2002])
        self.assertEqual(data["Geographic level"].tolist(), ["Oblast", "Municipality"])
        self.assertEqual(
            data[AREA_KEY_COL].tolist(),
            ["oblast:београд", "municipality:барајево"],
        )

    def test_excel_upload_uses_excel_loader_and_preserves_other_year_choice(self):
        uploaded_file = SimpleNamespace(
            name="census.xlsx",
            getvalue=lambda: b"excel",
        )
        parsed = pd.DataFrame({"Регион": ["Општина А"], "Срби": [10]})

        with patch(
            "app.load_and_clean", return_value=(parsed, ["Срби"])
        ) as excel_loader, patch("app.load_pdf_and_clean") as pdf_loader:
            data, _value_cols, overview_unavailable = load_uploaded_file(
                uploaded_file, OTHER_YEAR, 14, 1, 4, 3
            )

        excel_loader.assert_called_once_with(b"excel", "census.xlsx", 1, 4, 3, None)
        pdf_loader.assert_not_called()
        self.assertFalse(overview_unavailable)
        self.assertEqual(data[YEAR_COL].tolist(), [OTHER_YEAR])

    def test_preserves_published_macroregion_totals_without_municipality_parents(self):
        source = pd.DataFrame(
            [
                {
                    YEAR_COL: 2002,
                    AREA_KEY_COL: "macroregion:централна-србија",
                    "Регион": "Централна Србија",
                    "Geographic level": "Macroregion",
                    "Срби": 500,
                    "Serbia": "Република Србија",
                    "Macroregion": "Централна Србија",
                    "Oblast": pd.NA,
                    "Region": pd.NA,
                    "Municipality": pd.NA,
                },
                {
                    YEAR_COL: 2002,
                    AREA_KEY_COL: "municipality:београд",
                    "Регион": "Београд",
                    "Geographic level": "Municipality",
                    "Срби": 500,
                    "Serbia": "Република Србија",
                    "Macroregion": pd.NA,
                    "Oblast": pd.NA,
                    "Region": pd.NA,
                    "Municipality": "Београд",
                },
            ]
        )

        result = add_geographic_hierarchy_aggregates(source)
        filtered = filter_geographies(result, selected_levels=["Macroregion"])

        self.assertIn("Централна Србија", filtered["Регион"].tolist())
        self.assertEqual(filtered["Срби"].tolist(), [500])


class AppLayoutTests(unittest.TestCase):
    def test_bundled_data_sources_exist_and_can_be_selected(self):
        self.assertEqual(len(BUNDLED_DATASETS), 5)
        selected_names = [file_name for file_name, _year in BUNDLED_DATASETS]
        sources = get_bundled_data_files(selected_names)
        self.assertEqual(len(sources), 5)
        self.assertEqual(
            [source.name for source, _year in sources],
            selected_names,
        )

        one_source = get_bundled_data_files([selected_names[0]])
        self.assertEqual(len(one_source), 1)
        self.assertEqual(one_source[0][1], 2011)

        second_source = get_bundled_data_files([selected_names[1]])
        self.assertEqual(len(second_source), 1)
        self.assertEqual(second_source[0][1], 2022)

    def test_uploaded_data_and_filters_render_in_main_page(self):
        app = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py")
        ).run(timeout=30)
        app.multiselect[0].set_value([]).run(timeout=30)
        csv_buffer = io.BytesIO()
        pd.DataFrame(
            {"Регион": ["Општина А", "Општина Б"], "Срби": [100, 200]}
        ).to_csv(csv_buffer, index=False, encoding="utf-8-sig")

        app.file_uploader[0].upload(
            "popis2022.csv", csv_buffer.getvalue(), "text/csv"
        ).run(timeout=30)
        for control, value in zip(app.number_input, [0, 0, 0, 14]):
            control.set_value(value)
        app.run(timeout=30)

        self.assertEqual(
            [tab.label for tab in app.tabs],
            ["Table", "Chart", "Ethnic Distribution Changes Analysis"],
        )
        self.assertFalse(app.sidebar.tabs)
        self.assertEqual(len(app.dataframe), 2)
        self.assertEqual(len(app.dataframe[1].value), 2)

        app.multiselect[1].set_value(["Municipality"])
        app.run(timeout=30)
        selected_area = app.multiselect[2].options[0]
        app.multiselect[2].set_value([selected_area])
        app.run(timeout=30)

        self.assertEqual(len(app.dataframe[1].value), 1)
        self.assertEqual(app.dataframe[1].value["Регион"].tolist(), [selected_area])


if __name__ == "__main__":
    unittest.main()
