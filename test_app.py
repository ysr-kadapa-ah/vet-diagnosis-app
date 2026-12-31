import base64
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import engine
import storage

HERE = Path(__file__).parent
TABLE = HERE / "disease_table.xlsx"
diseases, scores = engine.load_table(TABLE)

CASES = {
    "Simple indigestion": (101.5, ["Off feed", "Rumen movements", "Sudden milk", "Several"]),
    "Frothy bloat": (101.5, ["Left flank", "Froth", "Lush", "Noisy"]),
    "Free-gas bloat": (101.5, ["Left flank", "Gas released", "Rumen movements", "Noisy"]),
    "Ruminal acidosis": (99, ["Off feed", "Rumen fluid", "Ate excess", "Watery"]),
    "Rumen impaction": (101.5, ["Off feed", "Rumen firm", "Scanty", "Dry coarse"]),
    "Traumatic reticuloperitonitis (TRP)": (103.5, ["Off feed", "Sudden milk", "Grunt"]),
    "Ketosis": (101.5, ["Sudden milk", "Refuses", "Calved", "Acetone"]),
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


def test_every_sign_can_be_ticked_once():
    shown = [s for g in engine.grouped_signs(scores).values() for s in g]
    assert sorted(shown) == sorted(s for s in scores.index if not s.startswith("Temperature"))
    assert "Other" not in engine.grouped_signs(scores)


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
    d2 = pd.concat([d, pd.DataFrame([{"Disease": "Milk fever", "Cautions": "x"}])], ignore_index=True)
    d2.loc[d2["Disease"] == "Ketosis", "Your check"] = "Remove"
    s2 = pd.concat([s, pd.DataFrame([{"Sign": "Cold ears", "Ketosis": 0}])], ignore_index=True)
    s2["Milk fever"] = [0] * len(s) + [3]
    write(tmp_path / "a.xlsx", d2, s2)
    dd, ss = engine.load_table(tmp_path / "a.xlsx")
    assert "Milk fever" in dd.index and "Ketosis" not in dd.index and "Ketosis" not in ss.columns
    assert engine.grouped_signs(ss)["Other"] == ["Cold ears"]
    write(tmp_path / "b.xlsx", d2, s)
    with pytest.raises(engine.TableError, match="Milk fever"):
        engine.load_table(tmp_path / "b.xlsx")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "LOCAL_FILE", tmp_path / "cases.csv")
    return AppTest.from_file(str(HERE / "app.py"), default_timeout=30).run()


def tick(app, start):
    for p in app.button_group:
        for o in p.options:
            label = getattr(o, "content", o)
            if label.startswith(start):
                p.set_value(list(p.value or []) + [label])
                return
    raise AssertionError(start)


def test_screen_full_case(app, tmp_path):
    assert not app.exception
    app.number_input(key="t0").set_value(105.2)
    for s in ["Off feed", "Superficial", "Ticks", "Pale"]:
        tick(app, s)
        app.run()
    assert not app.exception
    assert app.expander[1].label.startswith("1. Theileriosis · 11 points")
    [b for b in app.button if b.label == "Save case"][0].click().run()
    assert not app.exception and app.success[0].value == "Case saved"
    saved = storage.LocalStore().load()
    assert len(saved) == 1 and saved.iloc[0]["app_top_3"].startswith("Theileriosis (11)")
    assert app.number_input(key="t1").value is None
    page = [p for p in app.button_group if p.value == "New case" or p.value == ["New case"]][0]
    page.set_value("Saved cases" if isinstance(page.value, str) else ["Saved cases"]).run()
    assert not app.exception and app.metric[0].value == "1"
    app.selectbox[1].select("Theileriosis")
    [b for b in app.button if b.label == "Save changes"][0].click().run()
    assert not app.exception
    assert storage.LocalStore().load().iloc[0]["final_diagnosis"] == "Theileriosis"


def test_screen_anthrax_alert_with_one_sign(app):
    tick(app, "Sudden death")
    app.run()
    assert not app.exception and "DO NOT open the carcass" in app.error[0].value


class Reply:
    def __init__(self, code, body=None):
        self.status_code, self._b = code, body

    def json(self):
        return self._b


def test_github_store_creates_retries_and_never_doubles(monkeypatch):
    state = {"raw": None, "sha": 0, "clash": 1}

    def get(url, **k):
        if not url.endswith("cases.csv"):
            return Reply(200, {"private": state.get("private", True)})
        if state["raw"] is None:
            return Reply(404)
        return Reply(200, {"content": state["raw"], "sha": str(state["sha"])})

    def put(url, json, **k):
        if state["clash"]:
            state["clash"] -= 1
            return Reply(409)
        if state["raw"] is not None and json.get("sha") != str(state["sha"]):
            return Reply(409)
        state["raw"], state["sha"] = json["content"], state["sha"] + 1
        return Reply(201)

    monkeypatch.setattr(storage.requests, "get", get)
    monkeypatch.setattr(storage.requests, "put", put)
    s = storage.GitHubStore("t", "a/b")
    for cid in ["1", "1", "2"]:
        storage.add_case(s, {"case_id": cid, "notes": "తెలుగు, \"x\"\nline"})
    assert list(s.load()["case_id"]) == ["1", "2"]
    assert s.load().iloc[0]["notes"] == "తెలుగు, \"x\"\nline"
    state["private"] = False
    with pytest.raises(storage.SaveError, match="public"):
        storage.add_case(s, {"case_id": "3"})
    assert len(s.load()) == 2
    monkeypatch.setattr(storage.requests, "get", lambda *a, **k: Reply(401))
    with pytest.raises(storage.SaveError):
        storage.add_case(s, {"case_id": "3"})
