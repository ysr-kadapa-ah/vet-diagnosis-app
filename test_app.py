from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import engine

HERE = Path(__file__).parent
TABLE = HERE / "disease_table.xlsx"
diseases, scores, groups = engine.load_table(TABLE)

CASES = {
    "Simple indigestion": (101.5, ["Off feed", "Rumen movements", "Sudden milk", "Several"]),
    "Frothy bloat": (101.5, ["Left flank", "Froth", "Lush", "Noisy"]),
    "Free-gas bloat": (101.5, ["Left flank", "Gas released", "Rumen movements", "Noisy"]),
    "Ruminal acidosis": (99, ["Off feed", "Rumen fluid", "Ate excess", "Watery diarrhoea"]),
    "Rumen impaction": (101.5, ["Off feed", "Rumen firm", "Scanty", "Dry coarse"]),
    "Traumatic reticuloperitonitis (TRP)": (103.5, ["Off feed", "Sudden milk", "Grunt"]),
    "Ketosis": (101.5, ["Sudden milk", "Refuses", "Calved within 8", "Acetone"]),
    "Theileriosis": (105.2, ["Off feed", "Superficial", "Ticks", "Pale"]),
    "Babesiosis": (106, ["Off feed", "Coffee", "Ticks", "Yellow"]),
    "Anaplasmosis": (103.5, ["Off feed", "Pale", "Yellow", "Scanty"]),
    "Haemorrhagic septicaemia (HS)": (105.5, ["Hot painful", "Noisy", "Heavy"]),
    "Black quarter (BQ)": (100, ["Sudden lameness", "Crackling", "Off feed"]),
    "Ephemeral fever": (105, ["Stiffness", "Sudden milk", "Several"]),
    "Foot and mouth disease (FMD)": (104.5, ["Mouth or foot", "Heavy", "Several"]),
    "Lumpy skin disease (LSD)": (104.5, ["Skin nodules", "Superficial", "Sudden milk"]),
}


def full(starts):
    out = []
    for s in starts:
        hit = [x for x in scores.index if x.startswith(s)]
        assert len(hit) == 1, s
        out += hit
    return out


@pytest.mark.parametrize("name", CASES)
def test_typical_case_ranks_first(name):
    temp, starts = CASES[name]
    res = engine.rank(scores, full(starts) + [engine.temperature_sign(scores, temp)])
    assert res[0].disease == name and res[0].score > res[1].score


def test_every_temperature_maps_to_one_sign():
    for t in range(900, 1121):
        assert engine.temperature_sign(scores, t / 10)
    assert "normal" in engine.temperature_sign(scores, 102.8)
    assert "102.9" in engine.temperature_sign(scores, 103.9)
    assert "104" in engine.temperature_sign(scores, 104.0)
    assert engine.temperature_sign(scores, None) is None


def top_signs(name, n=4):
    """The strongest signs of a disease, with its usual temperature. Table order breaks ties."""
    col = scores[name]
    temp = [x for x in scores.index if groups[x] == "Temperature"]
    ticks = col[[x for x in scores.index if x not in temp]]
    best = ticks[ticks > 0].sort_values(ascending=False, kind="stable").head(n)
    return list(best.index) + [col[temp].idxmax()]


@pytest.mark.parametrize("name", list(diseases.index))
def test_each_disease_ranks_first_on_its_own_signs(name):
    applies = engine.text(diseases.loc[name, "Applies to"]).lower()
    for animal, fits in engine.ANIMALS.items():
        if applies in fits:
            res = engine.rank(scores, top_signs(name), engine.fits_animal(diseases, animal))
            assert res[0].disease == name, [(r.disease, r.score) for r in res[:3]]
            assert len(res) == 1 or res[0].score > res[1].score, [(r.disease, r.score) for r in res[:3]]


def test_groups_and_animals():
    shown = [s for g in engine.grouped_signs(groups).values() for s in g]
    assert sorted(shown) == sorted(s for s in scores.index if not s.startswith("Temperature"))
    assert "Milk fever" not in engine.fits_animal(diseases, "Bull or bullock")
    assert "Urinary blockage" in engine.fits_animal(diseases, "Male calf")
    assert "Calf scours" not in engine.fits_animal(diseases, "Cow")


def test_banned_and_volume():
    assert "ketoprofen" in engine.banned_in("Inj. Ketoprofen 10 mL")
    assert not engine.banned_in("meloxicam")
    for _, r in diseases.iterrows():
        assert not engine.banned_in(r["Treatment line"], r["Dose, route, days"])
    assert engine.volume_ml(400, 2.5, 50) == 20
    assert engine.volume_ml(None, 2.5, 50) is None and engine.volume_ml(400, 2.5, 0) is None


def write(path, d, s):
    with pd.ExcelWriter(path) as w:
        d.to_excel(w, sheet_name="Diseases", index=False)
        s.to_excel(w, sheet_name="Sign scores", index=False)


def test_new_disease_remove_and_bad_name(tmp_path):
    d, s = pd.read_excel(TABLE, sheet_name="Diseases"), pd.read_excel(TABLE, sheet_name="Sign scores")
    d2 = pd.concat([d, pd.DataFrame([{"Disease": "New one", "Applies to": "All"}])], ignore_index=True)
    d2.loc[d2["Disease"] == "Ketosis", "Your check"] = "Remove"
    s2 = pd.concat([s, pd.DataFrame([{"Sign": "New sign", "Group": "Eye"}])], ignore_index=True)
    s2["New one"] = [0] * len(s) + [3]
    write(tmp_path / "a.xlsx", d2, s2)
    dd, ss, gg = engine.load_table(tmp_path / "a.xlsx")
    assert "New one" in dd.index and "Ketosis" not in dd.index and "Ketosis" not in ss.columns
    assert "New sign" in engine.grouped_signs(gg)["Eye"]
    write(tmp_path / "b.xlsx", d2, s)
    with pytest.raises(engine.TableError, match="New one"):
        engine.load_table(tmp_path / "b.xlsx")
    d2.loc[d2["Disease"] == "New one", "Applies to"] = "Goat"
    write(tmp_path / "c.xlsx", d2, s2)
    with pytest.raises(engine.TableError, match="Applies to"):
        engine.load_table(tmp_path / "c.xlsx")


@pytest.fixture
def app():
    return AppTest.from_file(str(HERE / "app.py"), default_timeout=30).run()


def tick(app, start):
    for p in app.button_group:
        for o in p.options:
            label = getattr(o, "content", o)
            if label.startswith(start):
                p.set_value(list(p.value or []) + [label])
                return
    raise AssertionError(start)


def test_screen_full_case(app):
    assert not app.exception
    app.number_input(key="t0").set_value(105.2)
    tick(app, "Blood, skin and lymph nodes")
    app.run()
    for s in ["Off feed", "Superficial", "Ticks", "Pale"]:
        tick(app, s)
        app.run()
    assert not app.exception
    shown = [m.value for m in app.markdown]
    assert any(v.startswith("**1. Theileriosis** (11 points)") and "Ticks present" in v for v in shown)
    assert "#### 1. Theileriosis" in shown and "#### 2. Babesiosis" in shown
    assert sum(x.value.startswith("**Treatment:**") for x in app.success) >= 3
    assert not any("save" in b.label.lower() for b in app.button)
    app.number_input(key="w0").set_value(400)
    app.number_input(key="d0").set_value(2.5)
    app.number_input(key="s0").set_value(50).run()
    assert app.metric[0].value == "20.0 mL"
    app.button[0].click().run()
    assert not app.exception and app.number_input(key="t1").value is None
    assert not any("Theileriosis" in m.value for m in app.markdown)


def test_screen_anthrax_alert_with_one_sign(app):
    tick(app, "Sudden death")
    app.run()
    assert not app.exception and "DO NOT open the carcass" in app.error[0].value


def test_screen_lists_red_alerts_first(app):
    tick(app, "Nerves and behaviour")
    app.run()
    tick(app, "Changed or aggressive")
    app.run()
    tick(app, "Cannot swallow")
    app.run()
    assert not app.exception
    assert any("Rule these out first" in e.value and "Rabies" in e.value for e in app.error)


def test_treatment_shows_from_lookup_and_from_one_sign(app):
    app.selectbox(key="lookup").select("Choke").run()
    assert not app.exception
    assert any(x.value.startswith("**Treatment:**") for x in app.success)
    app.selectbox(key="lookup").set_value(None).run()
    assert not app.success
    tick(app, "Cannot stand up")
    app.run()
    assert not app.exception and any("Treatment" in x.value for x in app.success)


def test_every_disease_page_opens(app):
    for name in diseases.index:
        app.selectbox(key="lookup").select(name).run()
        assert not app.exception, name
        assert any(x.value.startswith("**Treatment:** ") and len(x.value) > 20 for x in app.success), name


def test_draft_note_is_visible_only_for_drafts(app):
    def notes():
        return any("Draft treatment" in c.value for c in app.caption)
    app.selectbox(key="lookup").select("Yoke gall").run()
    assert notes()
    app.selectbox(key="lookup").select("Milk fever").run()
    assert not notes()
