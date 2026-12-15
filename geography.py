import pandas as pd


LEVELS = ["Serbia", "Macroregion", "District", "Oblast", "Region", "Municipality"]
HIERARCHY_COLS = LEVELS.copy()


def classify_region(name):
    normalized = str(name).strip().casefold()
    normalized = normalized.replace("–", "-").replace("—", "-")
    normalized = " ".join(normalized.split())

    if normalized in {
        "србија", "република србија", "serbia", "republic of serbia"
    }:
        return "Serbia"
    if normalized in {
        "централна србија",
        "central serbia",
        "војводина",
        "vojvodina",
        "косово и метохија",
        "kosovo i metohija",
        "kosovo and metohija",
    }:
        return "Macroregion"
    if normalized == "град београд":
        return "Oblast"
    if "округ" in normalized or "okrug" in normalized:
        return "District"
    if "србија -" in normalized or "serbia -" in normalized:
        return "Macroregion"
    if "област" in normalized or "oblast" in normalized:
        return "Oblast"
    if "регион" in normalized or "region" in normalized:
        return "Region"
    return "Municipality"


def build_geographic_hierarchy(region_names, census_year=None):
    hierarchy = {column: pd.NA for column in HIERARCHY_COLS}
    levels = []
    aligned_rows = []

    for name in region_names:
        if (
            str(name).strip().casefold() == "град београд"
            and census_year != 2002
        ):
            name = "Београдска област"
        level = classify_region(name)
        levels.append(level)
        if level == "Serbia":
            hierarchy = {column: pd.NA for column in HIERARCHY_COLS}
            hierarchy["Serbia"] = name
        elif level == "Macroregion":
            hierarchy["Macroregion"] = name
            hierarchy["District"] = pd.NA
            hierarchy["Oblast"] = pd.NA
            hierarchy["Region"] = pd.NA
            hierarchy["Municipality"] = pd.NA
        elif level == "District":
            hierarchy["District"] = name
            hierarchy["Oblast"] = pd.NA
            hierarchy["Region"] = pd.NA
            hierarchy["Municipality"] = pd.NA
        elif level == "Oblast":
            hierarchy["Oblast"] = name
            if str(name).strip().casefold() == "београдска област":
                hierarchy["Region"] = "Београдски регион"
            hierarchy["Municipality"] = pd.NA
        elif level == "Region":
            if str(name).strip().casefold() == "град београд":
                hierarchy["Macroregion"] = pd.NA
                hierarchy["District"] = pd.NA
                hierarchy["Oblast"] = pd.NA
            hierarchy["Region"] = name
            hierarchy["Municipality"] = pd.NA
        else:
            hierarchy["Municipality"] = name
        aligned_rows.append(hierarchy.copy())

    return levels, pd.DataFrame(aligned_rows, columns=HIERARCHY_COLS)
