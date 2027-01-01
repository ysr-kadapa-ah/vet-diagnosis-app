"""Reads the disease table and ranks diseases. No Streamlit code here, so it can be tested alone."""
import re
from dataclasses import dataclass, field

import pandas as pd

SCORES_SHEET = "Sign scores"
DISEASES_SHEET = "Diseases"

# Signs filled automatically from the thermometer reading.
TEMP_HIGH = "temperature 104"
TEMP_MILD = "temperature 102.9"
TEMP_LOW = "temperature below"
TEMP_NORMAL = "temperature normal"

ANTHRAX_SIGN = "sudden death or bleeding"
MIN_SCORE = 3   # a disease below this is not listed
CLOSE_GAP = 1   # a gap this small between 1st and 2nd counts as "not separated"

BANNED = {
    "ketoprofen": "S.O. 3448(E), 31 July 2023",
    "aceclofenac": "S.O. 3448(E), 31 July 2023",
    "nimesulide": "S.O. 5633(E), 30 December 2024",
    "diclofenac": "G.S.R. 499(E), 4 July 2008",
    "chloramphenicol": "S.O. 1158(E), 12 March 2025 (food-producing animals)",
    "nitrofuran": "S.O. 1158(E), 12 March 2025 (food-producing animals)",
    "furazolidone": "S.O. 1158(E), 12 March 2025 (food-producing animals)",
    "nitrofurantoin": "S.O. 1158(E), 12 March 2025 (food-producing animals)",
    "nitrofurazone": "S.O. 1158(E), 12 March 2025 (food-producing animals)",
}

ALWAYS_SHOWN = "General"
# Which "Applies to" values fit each animal in the app.
ANIMALS = {
    "Cow": {"all", "adult", "adult female"},
    "Buffalo cow": {"all", "adult", "adult female"},
    "Calf": {"all", "calf"},
    "Male calf": {"all", "calf", "male"},
    "Bull or bullock": {"all", "adult", "male"},
}


class TableError(Exception):
    """The disease table has a problem the user must fix."""


@dataclass
class Result:
    disease: str
    score: int
    reasons: list = field(default_factory=list)
    against: list = field(default_factory=list)


def text(value) -> str:
    return "" if value is None or pd.isna(value) else str(value).strip()


def _match(short: str, full_names: list) -> str:
    """Link a column such as 'Acidosis' or 'HS' to its row, 'Ruminal acidosis' or '... (HS)'."""
    s = short.lower()
    exact = [f for f in full_names if f.lower() == s]
    if exact:
        return exact[0]
    found = [f for f in full_names if re.search(rf"\b{re.escape(s)}\b", f.lower())]
    if len(found) != 1:
        raise TableError(
            f'Column "{short}" in "{SCORES_SHEET}" matches {len(found)} rows in "{DISEASES_SHEET}". '
            "Use the same name in both tabs."
        )
    return found[0]


def load_table(source):
    """Return (diseases, scores, groups). scores is signs x disease names; groups maps sign to group."""
    try:
        diseases = pd.read_excel(source, sheet_name=DISEASES_SHEET)
        scores = pd.read_excel(source, sheet_name=SCORES_SHEET)
    except ValueError as err:
        raise TableError(f"The Excel file is missing a tab: {err}") from err

    diseases.columns = [str(c).strip() for c in diseases.columns]
    need = ["Disease", "Your check", "Your correction", "Temperature (°F)", "Key signs",
            "Supporting signs and history", "Confirm by", "Treatment line", "Dose, route, days", "Cautions", "Applies to"]
    missing = [c for c in need if c not in diseases.columns]
    if missing:
        raise TableError(f'"{DISEASES_SHEET}" is missing columns: {", ".join(missing)}')

    diseases = diseases[diseases["Disease"].map(text) != ""].copy()
    diseases["Disease"] = diseases["Disease"].map(text)
    if diseases["Disease"].duplicated().any():
        raise TableError("A disease name is repeated in the Diseases tab.")
    diseases = diseases.set_index("Disease")
    known = set().union(*ANIMALS.values())
    wrong = [d for d in diseases.index if text(diseases.loc[d, "Applies to"]).lower() not in known]
    if wrong:
        raise TableError(f'"Applies to" must be All, Adult, Adult female, Calf or Male for: {", ".join(wrong)}')

    scores = scores.rename(columns={scores.columns[0]: "Sign"})
    scores = scores[scores["Sign"].map(text) != ""].copy()
    scores["Sign"] = scores["Sign"].map(text)
    if scores["Sign"].duplicated().any():
        raise TableError("A sign is repeated in the Sign scores tab.")
    scores = scores.set_index("Sign")
    if "Group" not in scores.columns:
        raise TableError(f'"{SCORES_SHEET}" needs a Group column.')
    groups = {sign: text(g) or "Other" for sign, g in scores.pop("Group").items()}
    scores = scores.loc[:, [c for c in scores.columns if not str(c).startswith("Unnamed")]]
    scores.columns = [_match(str(c).strip(), list(diseases.index)) for c in scores.columns]
    if scores.columns.duplicated().any():
        raise TableError("Two score columns point to the same disease.")
    for col in scores.columns:
        numbers = pd.to_numeric(scores[col], errors="coerce")
        bad = scores[col].notna() & numbers.isna()
        if bad.any():
            raise TableError(f'Score for "{col}" at "{bad.idxmax()}" is not a number.')
        scores[col] = numbers.fillna(0).astype(int)

    unscored = [d for d in diseases.index if d not in scores.columns]
    if unscored:
        raise TableError(f"No score column for: {', '.join(unscored)}")

    removed = diseases.index[diseases["Your check"].map(text).str.lower() == "remove"]
    return diseases.drop(index=removed), scores.drop(columns=list(removed)), groups


def find_sign(scores, start):
    return next((s for s in scores.index if s.lower().startswith(start)), None)


def temperature_sign(scores, temp_f):
    if temp_f is None:
        return None
    if temp_f >= 104:
        return find_sign(scores, TEMP_HIGH)
    if temp_f >= 102.9:
        return find_sign(scores, TEMP_MILD)
    if temp_f < 100.4:
        return find_sign(scores, TEMP_LOW)
    return find_sign(scores, TEMP_NORMAL)


def grouped_signs(groups):
    """Signs to tick, by group. Temperature signs are left out because the reading fills them."""
    out = {}
    for sign, group in groups.items():
        if group != "Temperature":
            out.setdefault(group, []).append(sign)
    return out


def fits_animal(diseases, animal):
    return [d for d in diseases.index if text(diseases.loc[d, "Applies to"]).lower() in ANIMALS[animal]]


def rank(scores, signs, allowed=None):
    results = []
    for disease in (scores.columns if allowed is None else allowed):
        col = scores.loc[signs, disease]
        reasons = [s for s in col.sort_values(ascending=False, kind="stable").index if col[s] > 0]
        against = [s for s in col.index if col[s] < 0]
        total = int(col.sum())
        if total >= MIN_SCORE:
            results.append(Result(disease, total, reasons, against))
    return sorted(results, key=lambda r: -r.score)


def anthrax_alert(signs):
    return any(ANTHRAX_SIGN in s.lower() for s in signs)


def not_separated(results):
    """Names that score within CLOSE_GAP of the top one, when there is more than one."""
    if len(results) < 2:
        return []
    top = results[0].score
    close = [r.disease for r in results if top - r.score <= CLOSE_GAP]
    return close if len(close) > 1 else []


def banned_in(*texts):
    joined = " ".join(text(t) for t in texts).lower()
    return {drug: rule for drug, rule in BANNED.items() if drug in joined}


def volume_ml(weight_kg, dose_per_kg, strength_per_ml):
    if not weight_kg or not dose_per_kg or not strength_per_ml:
        return None
    return weight_kg * dose_per_kg / strength_per_ml
