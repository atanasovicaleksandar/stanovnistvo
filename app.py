import io
import math
import re
import unicodedata
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
import streamlit as st

from matplotlib.colors import ListedColormap

from geography import HIERARCHY_COLS, LEVELS, build_geographic_hierarchy
from pdf_parser import parse_ethnicity_pdf

# Kako srediti Crnogorce...

# 1. Get the original 20 colors as RGB tuples
tab20_colors = list(plt.cm.tab20.colors)

# 2. Define the 21st and 22nd colors (Hex or RGB tuples)
new_color = '#B59C7B' 
light_red = "#d45b46"

# 3. Append them to the list
tab20_colors.append(new_color)
tab20_colors.append(light_red)

# 4. Create the new colormap
custom_tab22 = ListedColormap(tab20_colors)

ID_COLS = ["Регион"]
YEAR_COL = "Год пописа"
AREA_KEY_COL = "Geographic key"
LEGACY_MACROREGION_COL = "Историјски макрорегион"
CENSUS_YEARS = [2022, 2011, 2002, 1991, 1981]
OTHER_YEAR = "Other year"
LEVELS = ["Serbia", "Macroregion", "Oblast", "Region", "Municipality"]
HIERARCHY_COLS = ["Serbia", "Macroregion", "Oblast", "Region", "Municipality"]
BUNDLED_DATA_DIR = Path(__file__).resolve().parent / "data"
BUNDLED_DATASETS = [
    (
        "1_stanovnistvo-prema-nacionalnoj-pripadnosti-i-polu-po-opstinamagradovima.xls",
        2011,
    ),
    ("stanovnistvo.xlsx", 2022),
    (
        "stanovnistvo-prema-nacionalnoj-pripadnosti-popis-1981.xls",
        1981,
    ),
    (
        "stanovnistvo-prema-nacionalnoj-pripadnosti-popis-1991.xlsx",
        1991,
    ),
    ("popis2002.pdf", 2002),
]
EXCLUDED_GROUPS = {
    "Укупно",
    "Укупно становништво",
    "Ukupno",
    "Ukupno stanovništvo",
    "Остали",
    "Остала",
    "Градска",
    "Регионална припадност",
    "Нису се изјаснили",
    "Непознато",
    "Ostali",
    "Ostala",
    "Gradska",
}
SUMMARY_GEOGRAPHIES = {
    "укупно", "свега", "укупно становништво", "градским", "у градским",
    "у осталим", "осталим", "сеоским",
}

LATIN_TO_CYRILLIC = str.maketrans({
    "a": "а", "b": "б", "v": "в", "g": "г", "d": "д", "đ": "ђ",
    "e": "е", "ž": "ж", "z": "з", "i": "и", "j": "ј", "k": "к",
    "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "r": "р",
    "s": "с", "t": "т", "ć": "ћ", "u": "у", "f": "ф", "h": "х",
    "c": "ц", "č": "ч", "š": "ш",
})

# Structural header -> short Serbian header
RENAME = {
    'Регион Област Град – општина': 'Регион',
}

LATIN_LOOKALIKES = str.maketrans({
    "A": "А", "a": "а", "O": "О", "o": "о",
})

LEGACY_ETHNICITY_TOKENS = (
    "срби", "црногорци", "хрвати", "македонци", "муслимани",
    "албанци", "бугари", "власи", "грци", "немци", "роми",
    "румуни", "руси", "словенци", "турци", "украјинци",
    "југословени", "шокци", "чеси", "словачки",
)


def normalize_header(value):
    value = str(value).replace("\u00a0", " ")
    value = re.sub(r"[–—−]", "-", value)
    return " ".join(value.split()).casefold()


def is_excluded_group(value):
    if value is None:
        return False
    normalized = normalize_header(value)
    if not normalized:
        return False
    if normalized in {normalize_header(group) for group in EXCLUDED_GROUPS}:
        return True
    return normalized in {
        "градским",
        "у градским",
        "осталим",
        "у осталим",
    } or normalized.startswith(
        ("у градским ", "у осталим ", "u gradskim ", "u ostalim ")
    )


def clean_column_name(value):
    value = str(value).replace("\u00a0", " ")
    value = re.sub(r"[–—−]", "-", value)
    parts = []
    for part in " ".join(value.split()).split(" "):
        has_cyrillic = any(
            "CYRILLIC" in unicodedata.name(character, "") for character in part
        )
        if has_cyrillic:
            part = part.translate(LATIN_LOOKALIKES)
            part = "".join(
                character for character in part
                if "LATIN" not in unicodedata.name(character, "")
            )
            parts.append(part)
        elif not any(
            "LATIN" in unicodedata.name(character, "") for character in part
        ):
            parts.append(part)
    return " ".join(part for part in parts if part)


def _legacy_census_file_name_looks_like_supported(name):
    lowered = (name or "").lower()
    return "popis" in lowered and ("1981" in lowered or "1991" in lowered)


def _infer_census_year(file_name):
    match = re.search(r"(?<!\d)(2022|2011|2002|1991|1981)(?!\d)", file_name or "")
    return int(match.group(1)) if match else None


def _normalized_geography_name(value):
    normalized = str(value).strip().casefold()
    normalized = re.sub(r"[–—−]", "-", normalized)
    normalized = re.sub(r"dž", "џ", normalized)
    normalized = re.sub(r"lj", "љ", normalized)
    normalized = re.sub(r"nj", "њ", normalized)
    normalized = normalized.translate(LATIN_TO_CYRILLIC)
    normalized = re.sub(r"[^\w]+", " ", normalized, flags=re.UNICODE)
    return " ".join(normalized.split())


def _canonical_geography_label(value, census_year=None):
    if value is None or pd.isna(value):
        return value
    label = str(value).strip()
    normalized = _normalized_geography_name(label)
    belgrade_oblast_name = (
        "Град Београд" if census_year == 2002 else "Београдска област"
    )
    canonical_names = {
        "град београд": belgrade_oblast_name,
        "београдска област град београд": belgrade_oblast_name,
        "г милановац": "Горњи Милановац",
        "горњи милановац": "Горњи Милановац",
        "срем карловци": "Сремски Карловци",
        "сремски карловци": "Сремски Карловци",
        "срем митровица": "Сремска Митровица",
        "сремска митровица": "Сремска Митровица",
        "кос каменица": "Косовска Каменица",
        "косовска каменица": "Косовска Каменица",
        "кос митровица": "Косовска Митровица",
        "косовска митровица": "Косовска Митровица",
    }
    if normalized in canonical_names:
        return canonical_names[normalized]
    if normalized in {"србија", "република србија"}:
        return "Република Србија"
    if not label.isupper():
        return label

    words = label.lower().title().split()
    lowercase_words = {"и", "у", "на", "из", "са", "за", "до", "област", "регион"}
    return " ".join(
        word.lower() if index > 0 and word.casefold() in lowercase_words else word
        for index, word in enumerate(words)
    )


SPECIAL_OBLAST_TO_REGION = {
    "београдска област": "Београдски регион",
    "град београд": "Београдски регион",
}


def _canonical_region_label(value, census_year=None):
    if value is None or pd.isna(value):
        return value
    return _canonical_geography_label(value, census_year)


def _geographic_level(value, census_year=None):
    raw_name = str(value).strip().casefold()
    if raw_name in {"serbia", "republic of serbia"}:
        return "Serbia"
    if _macroregion_label(value):
        return "Macroregion"

    normalized = _normalized_geography_name(value)
    words = normalized.split()
    if normalized in {"србија", "република србија"}:
        return "Serbia"
    if normalized in {
        "србија север", "србија југ",
        "република србија север", "република србија југ",
        "србијасевер", "србијајуг",
    }:
        return "Macroregion"
    if "област" in words or "округ" in words or "okrug" in words:
        return "Oblast"
    if normalized == "град београд":
        return "Oblast"
    if "регион" in words:
        return "Region"
    if normalized in SUMMARY_GEOGRAPHIES or normalized.startswith(
        ("укупно ", "свега ", "у градским ", "у осталим ", "у сеоским ")
    ):
        return None
    return "Municipality"


def _geographic_key(name, level):
    if level == "Serbia":
        return "serbia:република-србија"
    normalized = _normalized_geography_name(name)
    if level.casefold() == "oblast" and normalized in {
        "град београд",
        "београдска област",
        "београдска област град београд",
    }:
        return "oblast:београд"
    normalized = re.sub(r"^(општина|град|муниципалитет)\s+", "", normalized)
    return f"{level.casefold()}:{normalized.replace(' ', '-')}"


def filter_geographies(data, selected_regions=(), selected_levels=()):
    if selected_regions:
        filtered = data[data[AREA_KEY_COL].isin(selected_regions)]
        if selected_levels:
            filtered = filtered[filtered["Geographic level"].isin(selected_levels)]
        return filtered
    if selected_levels:
        return data[data["Geographic level"].isin(selected_levels)]
    return data[data["Geographic level"].eq("Municipality")]


def area_options_for_levels(area_labels, selected_levels=(), search_text=""):
    levels = selected_levels or ("Municipality",)
    options = area_labels.loc[area_labels["Geographic level"].isin(levels)]
    normalized_query = _normalized_geography_name(search_text) if search_text else ""
    if normalized_query:
        matches = options["Регион"].map(
            lambda name: normalized_query in _normalized_geography_name(name)
        )
        options = options.loc[matches]
    return options


def ambiguous_2022_hierarchy_keys(reference_rows):
    parent_columns = [column for column in HIERARCHY_COLS if column != "Municipality"]
    ambiguous_keys = set()
    for area_key, rows in reference_rows.groupby(AREA_KEY_COL):
        if any(rows[column].dropna().nunique() > 1 for column in parent_columns):
            ambiguous_keys.add(area_key)
    return ambiguous_keys


def municipality_match_report(data):
    municipalities = data[data["Geographic level"].eq("Municipality")]
    keys_by_year = {
        year: set(rows[AREA_KEY_COL])
        for year, rows in municipalities.groupby(YEAR_COL)
    }
    if not keys_by_year:
        return pd.DataFrame()
    common_keys = set.intersection(*keys_by_year.values())

    report_rows = []
    for year, keys in sorted(keys_by_year.items()):
        unmatched_keys = keys - common_keys
        unmatched_names = municipalities.loc[
            municipalities[YEAR_COL].eq(year)
            & municipalities[AREA_KEY_COL].isin(unmatched_keys),
            "Регион",
        ].drop_duplicates()
        report_rows.append(
            {
                YEAR_COL: year,
                "Municipalities": len(keys),
                "Matched across all years": len(keys & common_keys),
                "Without match": len(unmatched_keys),
                "Areas without match": ", ".join(sorted(unmatched_names.astype(str))),
            }
        )
    return pd.DataFrame(report_rows)


def _legacy_tuple_label(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).replace("\n", " ").replace("\r", " ")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\s*1\)\s*$", "", text)
    text = re.sub(r"[–—−]", "-", text)
    text = re.sub(r"\s*-\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _legacy_group_name(value):
    text = _legacy_tuple_label(value)
    if not text:
        return ""
    lowered = text.casefold()
    lowered = re.sub(r"\s*[-–—−]\s*", "", lowered)
    if lowered in {"укупно", "свега"}:
        return "Укупно"
    if lowered.startswith("национална") or lowered.startswith("национално"):
        return ""
    return text.strip()


def _legacy_summary_name(value):
    text = _legacy_tuple_label(value).casefold()
    if not text:
        return True
    return (
        text in {
            "укупно",
            "у к у п н о",
            "у градским",
            "у осталим",
            "градска",
            "остала",
        }
        or "у к у п н о" in text
        or text.startswith(("у градским ", "у осталим "))
    )


def _legacy_1991_geography_label(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    raw_label = str(value).replace("\n", " ").replace("\r", " ")
    raw_label = raw_label.replace("\u00a0", " ").strip()
    raw_label = re.sub(r"\s*1\)\s*$", "", raw_label)

    raw_label = re.sub(
        r"\s*[-–—−]\s*град\s*$",
        "",
        raw_label,
        flags=re.IGNORECASE,
    )
    city_prefix = re.match(
        r"^(?:београд|ниш)\s*[-–—−]\s*(.*)$",
        raw_label,
        flags=re.IGNORECASE,
    )
    if city_prefix:
        raw_label = city_prefix.group(1).strip()
    label = _legacy_tuple_label(raw_label)
    prefix = "београд"
    normalized_label = _normalized_geography_name(label)
    if label.casefold().startswith(prefix) and not normalized_label.startswith(
        ("београдски ", "београдска ")
    ):
        municipality = label[len(prefix):].strip()
        if municipality:
            label = municipality[0].upper() + municipality[1:]

    label = re.sub(r"^г\.\s*", "", label, flags=re.IGNORECASE).strip()
    if _normalized_geography_name(label) in {"г", "део г"}:
        return ""
    return label


def _macroregion_label(value):
    normalized = _normalized_geography_name(value)
    if normalized.startswith("ср србија") and "терит" in normalized and "ван сап" in normalized:
        return "Централна Србија"
    return {
        "централна србија": "Централна Србија",
        "војводина": "Војводина",
        "ап војводина": "Војводина",
        "сап војводина": "Војводина",
        "аутономна покрајина војводина": "Војводина",
        "социјалистичка аутономна покрајина војводина": "Војводина",
        "косово": "Косово и Метохија",
        "косово и метохија": "Косово и Метохија",
        "ап косово": "Косово и Метохија",
        "сап косово": "Косово и Метохија",
        "ап косово и метохија": "Косово и Метохија",
        "сап косово и метохија": "Косово и Метохија",
        "аутономна покрајина косово": "Косово и Метохија",
        "аутономна покрајина косово и метохија": "Косово и Метохија",
        "социјалистичка аутономна покрајина косово": "Косово и Метохија",
        "социјалистичка аутономна покрајина косово и метохија": "Косово и Метохија",
    }.get(normalized)


def _legacy_numeric_value(value):
    if value in (None, "", "-", "—"):
        return False
    if isinstance(value, (int, float)) and not pd.isna(value):
        return True
    text = str(value).strip()
    if not text or text in {"Укупно", "Национална припадност", "Национално се изјаснили"}:
        return False
    try:
        float(text.replace(",", "."))
        return True
    except ValueError:
        return False


def parse_legacy_census_excel(file_bytes, file_name, census_year=None):
    extension = file_name.rsplit(".", 1)[-1].lower()
    excel_engines = {
        "xls": "xlrd",
        "xlsx": "openpyxl",
        "xlsm": "openpyxl",
        "xlsb": "pyxlsb",
        "ods": "odf",
    }
    if extension not in excel_engines:
        raise ValueError(f"Unsupported legacy Excel type: .{extension}")
    census_year = census_year if census_year is not None else _infer_census_year(file_name)

    workbook = pd.read_excel(
        io.BytesIO(file_bytes),
        engine=excel_engines[extension],
        header=None,
    )

    header_idx = None
    for idx, row in workbook.iterrows():
        values = [
            _legacy_tuple_label(value)
            for value in row.tolist()
        ]
        nonempty = [value for value in values if value]
        if len(nonempty) < 4:
            continue
        if any(
            any(token in value.casefold() for token in LEGACY_ETHNICITY_TOKENS)
            for value in values[1:]
            if value
        ):
            header_idx = idx
            break
    if header_idx is None:
        raise ValueError("Could not detect an ethnicity header in the legacy census workbook.")

    header_values = [
        _legacy_group_name(value)
        for value in workbook.iloc[header_idx].tolist()[1:]
    ]
    groups = [group for group in header_values if group and not is_excluded_group(group)]
    if not groups:
        raise ValueError("No ethnicity groups found in the legacy census header.")

    current_macroregion = None
    rows = []
    for idx in range(header_idx + 1, len(workbook)):
        row = workbook.iloc[idx].tolist()
        first_cell = row[0] if row else ""
        if census_year in {1991, 2011}:
            first_cell = _legacy_1991_geography_label(first_cell)
        else:
            first_cell = _legacy_tuple_label(first_cell)
        if not first_cell or _legacy_summary_name(first_cell):
            continue
        row_macroregion = _macroregion_label(first_cell)
        if row_macroregion:
            first_cell = row_macroregion

        data_values = row[1:1 + len(groups)]
        data_values.extend([None] * (len(groups) - len(data_values)))
        has_data = any(_legacy_numeric_value(value) for value in data_values)

        if has_data:
            if row_macroregion:
                current_macroregion = row_macroregion
            records = {"Регион": first_cell}
            if current_macroregion:
                records[LEGACY_MACROREGION_COL] = current_macroregion
            for group, value in zip(groups, data_values):
                if _legacy_numeric_value(value):
                    records[group] = pd.to_numeric(value, errors="coerce")
                else:
                    records[group] = pd.NA
            rows.append(records)
            continue

        if row_macroregion:
            current_macroregion = row_macroregion

    if not rows:
        raise ValueError("Legacy census workbook had no parsable rows.")

    df = pd.DataFrame(rows)
    if not df.empty and groups:
        df = df.dropna(axis=0, how="all", subset=groups)
    return df.reset_index(drop=True)


# Possibly to filter out regions not in use...
#regions = []

@st.cache_data(show_spinner="Cleaning data...")
def load_and_clean(file_bytes, file_name, header_row, footer_rows, extra_cols, census_year=None):
    extension = file_name.rsplit(".", 1)[-1].lower()
    excel_engines = {
        "xls": "xlrd",
        "xlsx": "openpyxl",
        "xlsm": "openpyxl",
        "xlsb": "pyxlsb",
        "ods": "odf",
    }
    file_buffer = io.BytesIO(file_bytes)
    if extension == "csv":
        df = pd.read_csv(
            file_buffer, sep=None, engine="python", encoding="utf-8-sig", header=header_row
        )
    elif extension in excel_engines:
        if _legacy_census_file_name_looks_like_supported(file_name) or census_year in {1981, 1991}:
            return clean_dataframe(
                parse_legacy_census_excel(file_bytes, file_name, census_year),
                0,
                0,
                census_year,
            )
        df = pd.read_excel(
            file_buffer, engine=excel_engines[extension], header=header_row
        )
    else:
        raise ValueError(f"Unsupported file type: .{extension}")

    return clean_dataframe(df, footer_rows, extra_cols, census_year)


@st.cache_data(show_spinner="Reading PDF table...")
def load_pdf_and_clean(file_bytes, start_page, census_year=None):
    parsed = parse_ethnicity_pdf(file_bytes, start_page)
    overview_unavailable = parsed.attrs["overview_unavailable"]
    data, value_cols = clean_dataframe(parsed, census_year=census_year)
    return data, value_cols, overview_unavailable


class BundledDataFile:
    def __init__(self, path):
        self.name = path.name
        self._path = path

    def getvalue(self):
        return self._path.read_bytes()


def get_bundled_data_files(selected_names):
    sources = []
    selected = set(selected_names)
    for file_name, census_year in BUNDLED_DATASETS:
        if file_name in selected:
            path = BUNDLED_DATA_DIR / file_name
            if not path.is_file():
                raise FileNotFoundError(f"Bundled census file is missing: {path}")
            sources.append((BundledDataFile(path), census_year))
    return sources


def load_uploaded_file(
    uploaded_file, census_year, start_page, header_row, footer_rows, extra_cols
):
    is_pdf = uploaded_file.name.lower().endswith(".pdf")
    if is_pdf:
        data, value_cols, overview_unavailable = load_pdf_and_clean(
            uploaded_file.getvalue(),
            start_page,
            None if census_year == OTHER_YEAR else census_year,
        )
    else:
        if uploaded_file.name == (
            "1_stanovnistvo-prema-nacionalnoj-pripadnosti-i-polu-po-opstinamagradovima.xls"
        ):
            header_row = 2
        data, value_cols = load_and_clean(
            uploaded_file.getvalue(),
            uploaded_file.name,
            header_row,
            footer_rows,
            extra_cols,
            None if census_year == OTHER_YEAR else census_year,
        )
        overview_unavailable = False

    data = data.copy()
    data[YEAR_COL] = census_year
    year_for_classification = None if census_year == OTHER_YEAR else census_year
    data["Geographic level"] = data["Регион"].map(
        lambda name: _geographic_level(name, year_for_classification)
    )
    data = data.loc[data["Geographic level"].notna()].copy()
    data[AREA_KEY_COL] = [
        _geographic_key(name, level)
        for name, level in zip(data["Регион"], data["Geographic level"])
    ]
    return data, value_cols, overview_unavailable


def clean_dataframe(df, footer_rows=0, extra_cols=0, census_year=None):
    cleaned_columns = [clean_column_name(column) for column in df.columns]
    rename_by_normalized_header = {
        normalize_header(source): target for source, target in RENAME.items()
    }
    df.columns = [
        rename_by_normalized_header.get(normalize_header(column), column)
        for column in cleaned_columns
    ]
    df = df.replace(" ", pd.NA).dropna(axis=0, how="all")

    if footer_rows:
        df = df.iloc[:-footer_rows, :]
    if extra_cols:
        df = df.iloc[:, :-extra_cols]

    df = df.replace("-", pd.NA).rename(columns=RENAME)

    missing = [c for c in ID_COLS if c not in df.columns]
    if missing:
        raise ValueError(
            f"Expected columns not found: {missing}. Detected columns: "
            f"{list(df.columns)}. Check the header row setting."
        )

    # Fill merged-cell gaps only in the label columns.
    # (Forward-filling the numbers would copy values into cells that were '-'.)
    identity_cols = ID_COLS + (["Пол"] if "Пол" in df.columns else [])
    df[identity_cols] = df[identity_cols].ffill()
    region_names = df["Регион"].astype(str)
    normalized_region_names = (
        region_names.str.casefold()
        .str.replace(r"[–—−]", "-", regex=True)
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )
    excluded = region_names.str.contains(
        r"^(?:gradska|ostala|градска|остала)(?:\s|$)",
        case=False,
        regex=True,
        na=False,
    )
    excluded |= normalized_region_names.isin({
        "србија - север", "србија - југ", "srbija - sever", "srbija - jug"
    })
    df = df.loc[~excluded].copy()
    df["Регион"] = df["Регион"].map(
        lambda name: _canonical_region_label(name, census_year)
    )

    def classify_region(name):
        normalized = (
            str(name).strip().casefold().replace("–", "-").replace("—", "-")
        )
        normalized = " ".join(normalized.split())
        if normalized in {
            "србија", "република србија", "serbia", "republic of serbia"
        }:
            return "Serbia"
        if _macroregion_label(name):
            return "Macroregion"
        if normalized == "град београд":
            return "Oblast"
        if "србија -" in normalized or "serbia -" in normalized:
            return "Macroregion"
        geography_words = set(_normalized_geography_name(name).split())
        if geography_words.intersection({"област", "округ"}):
            return "Oblast"
        if "регион" in geography_words or "region" in normalized:
            return "Region"
        return "Municipality"

    df["Geographic level"] = df["Регион"].map(classify_region)

    source_macroregions = (
        df[LEGACY_MACROREGION_COL]
        if LEGACY_MACROREGION_COL in df.columns
        else pd.Series(pd.NA, index=df.index)
    )
    hierarchy = {column: pd.NA for column in HIERARCHY_COLS}
    aligned_rows = []
    for name, level, source_macroregion in zip(
        df["Регион"], df["Geographic level"], source_macroregions
    ):
        if level == "Serbia":
            hierarchy = {column: pd.NA for column in HIERARCHY_COLS}
            hierarchy["Serbia"] = name
        elif level == "Macroregion":
            hierarchy["Macroregion"] = name
            hierarchy["Oblast"] = pd.NA
            hierarchy["Region"] = pd.NA
            hierarchy["Municipality"] = pd.NA
        elif level == "Oblast":
            hierarchy["Oblast"] = name
            region_name = SPECIAL_OBLAST_TO_REGION.get(
                _normalized_geography_name(name)
            )
            if region_name:
                hierarchy["Region"] = region_name
            hierarchy["Municipality"] = pd.NA
        elif level == "Region":
            if str(name).strip().casefold() == "град београд":
                hierarchy["Macroregion"] = pd.NA
                hierarchy["Oblast"] = pd.NA
            hierarchy["Region"] = name
            hierarchy["Municipality"] = pd.NA
        else:
            hierarchy["Municipality"] = name
        if level != "Serbia" and pd.notna(source_macroregion):
            hierarchy["Macroregion"] = source_macroregion
        aligned_rows.append(hierarchy.copy())
    aligned = pd.DataFrame(aligned_rows, index=df.index)
    df[HIERARCHY_COLS] = aligned[HIERARCHY_COLS]
    df[AREA_KEY_COL] = [
        _geographic_key(name, level)
        for name, level in zip(df["Регион"], df["Geographic level"])
    ]
    if LEGACY_MACROREGION_COL in df.columns:
        df = df.drop(columns=[LEGACY_MACROREGION_COL])
    df = df.drop(columns=[column for column in EXCLUDED_GROUPS if column in df.columns])

    identity_cols = ID_COLS + [AREA_KEY_COL] + (["Пол"] if "Пол" in df.columns else [])
    value_cols = [c for c in df.columns if c not in identity_cols]
    value_cols = [
        c for c in value_cols
        if c not in HIERARCHY_COLS + ["Geographic level"] and not is_excluded_group(c)
    ]
    df[value_cols] = df[value_cols].apply(pd.to_numeric, errors="coerce")
    return df.reset_index(drop=True), value_cols


def add_geographic_hierarchy_aggregates(data):
    required = {YEAR_COL, AREA_KEY_COL, "Geographic level", *HIERARCHY_COLS}
    if not required.issubset(data.columns):
        return data

    municipality_rows = data[data["Geographic level"].eq("Municipality")].copy()
    if municipality_rows.empty:
        return data

    reference_rows = municipality_rows[municipality_rows[YEAR_COL].eq(2022)]
    if not reference_rows.empty:
        parent_hierarchy_columns = [
            column for column in HIERARCHY_COLS if column != "Municipality"
        ]
        ambiguous_keys = ambiguous_2022_hierarchy_keys(reference_rows)
        hierarchy_by_area = {}
        for area_key, rows in reference_rows.groupby(AREA_KEY_COL):
            if area_key in ambiguous_keys:
                continue
            hierarchy = {}
            for column in parent_hierarchy_columns:
                values = rows[column].dropna().drop_duplicates()
                hierarchy[column] = values.iloc[0] if not values.empty else pd.NA
            hierarchy_by_area[area_key] = hierarchy

        for column in parent_hierarchy_columns:
            mapped_values = municipality_rows[AREA_KEY_COL].map(
                {
                    area_key: hierarchy[column]
                    for area_key, hierarchy in hierarchy_by_area.items()
                    if pd.notna(hierarchy[column])
                }
            )
            has_reference = mapped_values.notna()
            municipality_rows.loc[has_reference, column] = mapped_values.loc[has_reference]

    value_cols = [
        column
        for column in municipality_rows.columns
        if column not in {YEAR_COL, *ID_COLS, AREA_KEY_COL, "Geographic level", *HIERARCHY_COLS}
        and not is_excluded_group(column)
    ]
    if not value_cols:
        return data

    aggregated_rows = []

    def append_grouped_rows(frame, level_name, label_column, group_columns):
        frame = frame.loc[frame[label_column].notna()]
        if frame.empty:
            return
        grouped = frame.groupby(group_columns, dropna=False, as_index=False)[value_cols].sum()
        for _, grouped_row in grouped.iterrows():
            label = grouped_row[label_column]
            record = {
                YEAR_COL: grouped_row[YEAR_COL],
                "Регион": label,
                AREA_KEY_COL: _geographic_key(str(label), level_name),
                "Geographic level": level_name,
            }
            for column in HIERARCHY_COLS:
                record[column] = grouped_row[column] if column in group_columns else pd.NA
            for column in value_cols:
                record[column] = grouped_row[column]
            aggregated_rows.append(record)

    for year, frame in municipality_rows.groupby(YEAR_COL, dropna=False):
        total = frame[value_cols].sum()
        serbia_name = frame["Serbia"].dropna().iloc[0] if frame["Serbia"].notna().any() else "Република Србија"
        serbia_record = {
            YEAR_COL: year,
            "Регион": serbia_name,
            AREA_KEY_COL: _geographic_key(str(serbia_name), "Serbia"),
            "Geographic level": "Serbia",
        }
        for column in HIERARCHY_COLS:
            serbia_record[column] = serbia_name if column == "Serbia" else pd.NA
        serbia_record.update(total.to_dict())
        aggregated_rows.append(serbia_record)

        append_grouped_rows(
            frame,
            "Macroregion",
            "Macroregion",
            [YEAR_COL, "Serbia", "Macroregion"],
        )
        append_grouped_rows(
            frame,
            "Region",
            "Region",
            [YEAR_COL, "Serbia", "Macroregion", "Region"],
        )
        append_grouped_rows(
            frame,
            "Oblast",
            "Oblast",
            [YEAR_COL, "Serbia", "Macroregion", "Region", "Oblast"],
        )

    generated_rows = pd.DataFrame(aggregated_rows)
    if not generated_rows.empty:
        existing_keys = set(
            zip(
                municipality_rows[YEAR_COL],
                municipality_rows[AREA_KEY_COL],
            )
        )
        generated_keys = list(zip(generated_rows[YEAR_COL], generated_rows[AREA_KEY_COL]))
        generated_rows = generated_rows.loc[
            [key not in existing_keys for key in generated_keys]
        ]

    return pd.concat(
        [municipality_rows, generated_rows],
        ignore_index=True,
        sort=False,
    )


def to_excel_bytes(df):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Data")
    return buf.getvalue()


def kl_divergence(reference_counts, comparison_counts, epsilon=1e-12):
    labels = sorted(set(reference_counts) | set(comparison_counts))
    reference = pd.Series(reference_counts).reindex(labels, fill_value=0).clip(lower=0)
    comparison = pd.Series(comparison_counts).reindex(labels, fill_value=0).clip(lower=0)
    reference_total = float(reference.sum())
    comparison_total = float(comparison.sum())
    if reference_total <= 0 or comparison_total <= 0:
        raise ValueError("Both distributions must contain positive population counts.")

    p = reference.to_numpy(dtype=float) / reference_total
    q = comparison.to_numpy(dtype=float) / comparison_total
    p = p + epsilon
    q = q + epsilon
    p = p / p.sum()
    q = q / q.sum()
    return float(sum(p_i * math.log(p_i / q_i) for p_i, q_i in zip(p, q)))


def ethnic_distribution_change(view, groups, reference_year, comparison_year):
    available_groups = [group for group in groups if not is_excluded_group(group)]
    if not available_groups:
        raise ValueError("Select at least one ethnic group.")

    reference_rows = view[view[YEAR_COL].eq(reference_year)]
    comparison_rows = view[view[YEAR_COL].eq(comparison_year)]
    if reference_rows.empty or comparison_rows.empty:
        raise ValueError("Both selected census years must contain data.")

    reference_counts = {}
    comparison_counts = {}
    table_rows = []
    for group in available_groups:
        reference_count = pd.to_numeric(
            reference_rows[group], errors="coerce"
        ).fillna(0).clip(lower=0).sum()
        comparison_count = pd.to_numeric(
            comparison_rows[group], errors="coerce"
        ).fillna(0).clip(lower=0).sum()
        reference_counts[group] = float(reference_count)
        comparison_counts[group] = float(comparison_count)

    reference_total = sum(reference_counts.values())
    comparison_total = sum(comparison_counts.values())
    if reference_total <= 0 or comparison_total <= 0:
        raise ValueError("The selected years must have positive ethnic population counts.")

    for group in available_groups:
        reference_share = 100 * reference_counts[group] / reference_total
        comparison_share = 100 * comparison_counts[group] / comparison_total
        table_rows.append(
            {
                "Ethnic group": group,
                f"{reference_year} count": reference_counts[group],
                f"{comparison_year} count": comparison_counts[group],
                f"{reference_year} share (%)": reference_share,
                f"{comparison_year} share (%)": comparison_share,
                "Change (percentage points)": comparison_share - reference_share,
            }
        )

    table = pd.DataFrame(table_rows)
    table["Change (percentage points)"] = table[
        "Change (percentage points)"
    ].round(4)
    divergence = kl_divergence(reference_counts, comparison_counts)
    return table.sort_values(
        "Change (percentage points)",
        key=lambda values: values.abs(),
        ascending=False,
    ).reset_index(drop=True), divergence


def build_distribution_change_figure(change_table, reference_year, comparison_year):
    table = change_table.sort_values("Change (percentage points)")
    fig, ax = plt.subplots(
        figsize=(max(8, 0.45 * len(table)), 5)
    )
    labels = table["Ethnic group"].tolist()
    y = range(len(labels))
    height = 0.38
    ax.barh(
        [position - height / 2 for position in y],
        table[f"{reference_year} share (%)"],
        height=height,
        label=str(reference_year),
    )
    ax.barh(
        [position + height / 2 for position in y],
        table[f"{comparison_year} share (%)"],
        height=height,
        label=str(comparison_year),
    )
    ax.set_yticks(list(y), labels)
    ax.set_xlabel("Share of selected ethnic groups (%)")
    ax.legend()
    fig.tight_layout()
    return fig


def region_pivot(long, groups, top_n, as_share):
    has_year = YEAR_COL in long.columns
    year_count = long[YEAR_COL].nunique(dropna=True) if has_year else 0
    has_multiple_years = year_count > 1
    area_count = (
        long[AREA_KEY_COL].nunique(dropna=True)
        if AREA_KEY_COL in long.columns
        else long["Регион"].nunique(dropna=True)
    )
    one_area_across_years = has_multiple_years and area_count == 1
    index = (
        [YEAR_COL]
        if one_area_across_years
        else [YEAR_COL, "Регион"] if has_multiple_years
        else ["Регион"]
    )
    pv = long.pivot_table(index=index, columns="Група", values="Број становника", aggfunc="sum")
    pv = pv[[g for g in groups if g in pv.columns]]
    if has_multiple_years:
        pv = pv.sort_index()
        if not one_area_across_years:
            top_regions = (
                pv.groupby(level="Регион")
                .sum()
                .sum(axis=1)
                .nlargest(top_n)
                .index
            )
            pv = pv.loc[pv.index.get_level_values("Регион").isin(top_regions)]
    else:
        if has_year:
            pv = pv.sort_index()
        pv = pv.loc[pv.sum(axis=1).nlargest(top_n).index]
    if as_share:
        pv = pv.div(pv.sum(axis=1), axis=0) * 100
    return pv


def build_figure(kind, long, groups, top_n, as_share, log_scale, title):
    sns.set_theme(style="whitegrid")
    n = max(len(groups), 1)
    has_multiple_years = (
        YEAR_COL in long.columns and long[YEAR_COL].nunique(dropna=True) > 1
    )
    hue = YEAR_COL if has_multiple_years else None

    if kind == "Grouped bar (by group)":
        fig, ax = plt.subplots(figsize=(max(8, 0.9 * n), 5))
        sns.barplot(data=long, x="Група", y="Број становника", hue=hue,
                    order=groups, estimator="sum", errorbar=None, ax=ax)
        if log_scale:
            ax.set_yscale("log")
        else:
            ax.ticklabel_format(useOffset=False, style="plain", axis="y")

    elif kind == "Boxplot (spread across regions)":
        fig, ax = plt.subplots(figsize=(max(8, 0.9 * n), 5))
        sns.boxplot(data=long, x="Група", y="Број становника", hue=hue, order=groups, ax=ax)
        if log_scale:
            ax.set_yscale("log")

    elif kind == "Trend (by census year)":
        fig, ax = plt.subplots(figsize=(max(8, 0.9 * n), 5))
        sns.lineplot(
            data=long,
            x=YEAR_COL,
            y="Број становника",
            hue="Група",
            estimator="sum",
            errorbar=None,
            marker="o",
            ax=ax,
        )
        ax.set_xticks(sorted(long[YEAR_COL].dropna().unique()))
        if log_scale:
            ax.set_yscale("log")
        else:
            ax.ticklabel_format(useOffset=False, style="plain", axis="y")

    elif kind == "Stacked bar (by region)":
        pv = region_pivot(long, groups, top_n, as_share)
        fig, ax = plt.subplots(figsize=(max(8, 0.6 * len(pv)), 6))
        pv.plot(kind="bar", stacked=True, ax=ax,
            color=sns.color_palette(custom_tab22.colors, n_colors=len(pv.columns)))
        ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left")
        ax.set_ylabel("%" if as_share else "Број становника")

        ax.ticklabel_format(useOffset=False, style="plain", axis="y")


    else:  # Heatmap
        pv = region_pivot(long, groups, top_n, as_share)
        fig, ax = plt.subplots(figsize=(max(7, 0.9 * n), max(4, 0.4 * len(pv))))
        annotate = pv.size <= 200
        sns.heatmap(pv, annot=annotate, fmt=".1f" if as_share else ",.0f",
                    cmap="YlGnBu", ax=ax)

    ax.set_xlabel("")
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return fig


def main():
    st.set_page_config(page_title="Sredi mi podatke!!!", layout="wide")

    # ------------------------------------------------------------------ UI
    st.title("Sredi mi podatke!")

    bundled_year_by_name = dict(BUNDLED_DATASETS)
    bundled_names = [file_name for file_name, _year in BUNDLED_DATASETS]
    selected_bundled_names = st.multiselect(
        "Bundled census datasets",
        bundled_names,
        default=bundled_names,
        format_func=lambda name: f"{bundled_year_by_name[name]} - {name}",
    )

    uploaded_files = st.file_uploader(
        "Upload additional Excel, CSV, or PDF files",
        type=["xls", "xlsx", "xlsm", "xlsb", "ods", "csv", "pdf"],
        accept_multiple_files=True,
    )

    try:
        selected_sources = get_bundled_data_files(selected_bundled_names)
    except FileNotFoundError as error:
        st.error(str(error))
        st.stop()

    selected_sources.extend(
        (uploaded_file, None) for uploaded_file in (uploaded_files or [])
    )

    if not selected_sources:
        st.info("Select at least one bundled dataset or upload a file to get started.")
        st.stop()

    with st.sidebar:
        with st.expander("File layout (advanced)"):
            header_row = st.number_input("Header row (0-based)", min_value=0, value=1)
            footer_rows = st.number_input("Footer rows to drop", min_value=0, value=4)
            extra_cols = st.number_input("Trailing columns to drop", min_value=0, value=3)
        start_page = st.number_input("PDF table starts at page", min_value=1, value=14)
        st.header("Census years")
        file_years = []
        year_options = [*CENSUS_YEARS, OTHER_YEAR]
        for index, (source_file, bundled_year) in enumerate(selected_sources):
            inferred_year = bundled_year or _infer_census_year(source_file.name)
            default_year = inferred_year if inferred_year in CENSUS_YEARS else OTHER_YEAR
            selected_year = st.selectbox(
                source_file.name,
                year_options,
                index=year_options.index(default_year),
                key=f"census_year_{index}_{bundled_year or 'upload'}_{source_file.name}",
            )
            file_years.append(selected_year)

    data_frames = []
    value_cols = []
    for source_file, census_year in zip(
        (source for source, _bundled_year in selected_sources),
        file_years,
    ):
        try:
            data, current_value_cols, overview_unavailable = load_uploaded_file(
                source_file,
                census_year,
                int(start_page),
                int(header_row),
                int(footer_rows),
                int(extra_cols),
            )
        except Exception as error:
            st.error(f"Could not read {source_file.name}: {error}")
            st.stop()

        if overview_unavailable:
            st.info(
                f"{source_file.name}: detailed census rows are loaded. "
                "The optional opening overview table was unavailable, so the "
                "supplemental Beograd-naselje row is omitted."
            )
        data_frames.append(data)
        value_cols.extend(column for column in current_value_cols if column not in value_cols)

    data = pd.concat(data_frames, ignore_index=True, sort=False)
    data = add_geographic_hierarchy_aggregates(data)

    with st.sidebar:
        st.header("Filters")
        levels = st.multiselect("Geographic levels (empty = municipalities)", LEVELS)
        area_labels = data[[AREA_KEY_COL, "Регион", "Geographic level"]].drop_duplicates()
        available_areas = area_options_for_levels(area_labels, levels)
        label_by_key = dict(zip(available_areas[AREA_KEY_COL], available_areas["Регион"]))
        regions = st.multiselect(
            "Region (empty = all)",
            list(label_by_key),
            format_func=lambda key: label_by_key[key],
        )
        if "Пол" in data.columns:
            genders = st.multiselect("Gender (empty = all)", list(data["Пол"].dropna().unique()))
        else:
            genders = []
        ethnic_groups = [
            column
            for column in value_cols
            if not is_excluded_group(column)
        ]
        default_groups = ethnic_groups[:6]
        groups = st.multiselect("Columns / groups", ethnic_groups, default=default_groups)

    view = filter_geographies(data, regions, levels)
    if genders:
        view = view[view["Пол"].isin(genders)]
    if not groups:
        st.warning("Pick at least one group in the sidebar.")
        st.stop()
    if view.empty:
        st.warning("No rows match these filters.")
        st.stop()

    identity_cols = [YEAR_COL] + ID_COLS + [AREA_KEY_COL]
    wide = view[identity_cols + ["Geographic level"] + HIERARCHY_COLS + groups]

    tab_table, tab_chart, tab_distribution = st.tabs([
        "Table",
        "Chart",
        "Ethnic Distribution Changes Analysis",
    ])

    with tab_table:
        with st.expander("Municipality matching across uploaded years"):
            st.caption(
                "Matches use normalized names, not official geographic codes. "
                "Unmatched areas need review; boundary changes may require a "
                "historical crosswalk."
            )
            st.dataframe(municipality_match_report(data), hide_index=True)
        st.caption(f"{len(wide)} rows")
        st.dataframe(wide)
        c1, c2 = st.columns(2)
        c1.download_button("Download CSV", wide.to_csv(index=False).encode("utf-8-sig"),
                           "populacija.csv", "text/csv")
        c2.download_button("Download Excel", to_excel_bytes(wide), "populacija.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    with tab_chart:
        st.caption(
            "The Region column mixes geographic levels. Select one area for a trend "
            "chart, and compare only years with compatible boundaries and definitions."
        )

        long = wide.melt(id_vars=identity_cols + ["Geographic level"] + HIERARCHY_COLS,
                         var_name="Група", value_name="Број становника").dropna(subset=["Број становника"])

        c1, c2, c3 = st.columns(3)
        chart_types = [
            "Grouped bar (by group)",
            "Stacked bar (by region)",
            "Heatmap (region x group)",
            "Boxplot (spread across regions)",
        ]
        if data[YEAR_COL].nunique() > 1:
            chart_types.append("Trend (by census year)")
        kind = c1.selectbox("Chart type", chart_types)
        title = c2.text_input("Title (optional)")
        top_n = c3.slider("Max regions shown", 3, 50, 15)

        o1, o2 = st.columns(2)
        as_share = o1.checkbox("Show shares (%) instead of counts (stacked bar, heatmap)")
        log_scale = o2.checkbox("Log scale (grouped bar, boxplot, trend)")

        if long.empty:
            st.warning("No numeric data for this selection.")
        elif kind == "Trend (by census year)" and len(regions) != 1:
            st.warning("Select exactly one region in the sidebar for a trend chart.")
        elif kind == "Trend (by census year)" and long[YEAR_COL].nunique() < 2:
            st.warning("The selected area has data for fewer than two census years.")
        else:
            fig = build_figure(kind, long, groups, top_n, as_share, log_scale, title)
            st.pyplot(fig)

            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
            plt.close(fig)
            st.download_button("Download chart (PNG)", buf.getvalue(), "chart.png", "image/png")

    with tab_distribution:
        st.caption(
            "Compare normalized ethnic distributions between two census years. "
            "KL divergence is calculated in nats: D_KL(reference || comparison). "
            "Values near zero indicate similar distributions."
        )

        available_years = sorted(view[YEAR_COL].dropna().unique().tolist())
        distribution_groups = [
            group for group in groups if not is_excluded_group(group)
        ]
        if len(available_years) < 2:
            st.warning("Select data from at least two census years.")
        elif not distribution_groups:
            st.warning("Pick at least one ethnic group in the sidebar.")
        else:
            c1, c2 = st.columns(2)
            reference_year = c1.selectbox(
                "Reference census year",
                available_years,
                index=0,
                key="distribution_reference_year",
            )
            remaining_comparison_years = [
                year for year in available_years if year != reference_year
            ]
            comparison_year = c2.selectbox(
                "Comparison census year",
                remaining_comparison_years,
                index=len(remaining_comparison_years) - 1,
                key="distribution_comparison_year",
            )

            try:
                change_table, divergence = ethnic_distribution_change(
                    view,
                    distribution_groups,
                    reference_year,
                    comparison_year,
                )
            except ValueError as error:
                st.warning(str(error))
            else:
                m1, m2 = st.columns(2)
                m1.metric(
                    "KL divergence",
                    f"{divergence:.6f}",
                    help=f"D_KL({reference_year} || {comparison_year})",
                )
                m2.metric(
                    "Largest absolute share change",
                    f"{change_table['Change (percentage points)'].abs().max():.2f} percentage points",
                )

                fig = build_distribution_change_figure(
                    change_table,
                    reference_year,
                    comparison_year,
                )
                st.pyplot(fig)
                plt.close(fig)

                st.dataframe(change_table, hide_index=True)
                c1, c2 = st.columns(2)
                c1.download_button(
                    "Download analysis CSV",
                    change_table.to_csv(index=False).encode("utf-8-sig"),
                    "ethnic_distribution_changes.csv",
                    "text/csv",
                )
                c2.download_button(
                    "Download analysis Excel",
                    to_excel_bytes(change_table),
                    "ethnic_distribution_changes.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )


if __name__ == "__main__":
    main()
