import hmac
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

import engine
import storage

TABLE = Path(__file__).parent / "disease_table.xlsx"
NOT_YET = "Not confirmed yet"
OTHER = "Other (write in notes)"
OUTCOMES = ["", "Under treatment", "Recovered", "Died", "Referred", "Not known"]

st.set_page_config(page_title="Vet case helper", page_icon="🐄", layout="centered")


def secret(name):
    try:
        return st.secrets.get(name, "")
    except FileNotFoundError:
        return ""


def check_password():
    wanted = secret("APP_PASSWORD")
    if not wanted or st.session_state.get("signed_in"):
        return
    typed = st.text_input("Password", type="password")
    if typed and hmac.compare_digest(typed.encode(), str(wanted).encode()):
        st.session_state["signed_in"] = True
        st.rerun()
    if typed:
        st.error("Wrong password")
    st.stop()


@st.cache_data
def load_table(changed_at):
    return engine.load_table(TABLE)


def get_store():
    token, repo = secret("GITHUB_TOKEN"), secret("GITHUB_REPO")
    if token and repo:
        return storage.GitHubStore(token, repo, secret("GITHUB_BRANCH") or "main")
    return storage.LocalStore()


def show_disease(row):
    get = lambda col: engine.text(row[col])
    if "RED ALERT" in get("Cautions"):
        st.error(get("Cautions"))
    if get("Your correction"):
        st.info(f"**Your correction:** {get('Your correction')}")
    st.markdown(f"**Expected temperature:** {get('Temperature (°F)')}")
    st.markdown(f"**Key signs:** {get('Key signs')}")
    st.markdown(f"**Also look for:** {get('Supporting signs and history')}")
    st.markdown(f"**Confirm by:** {get('Confirm by')}")
    st.markdown(f"**Treatment:** {get('Treatment line')}")
    if get("Dose, route, days"):
        st.markdown(f"**Dose:** {get('Dose, route, days')}")
    else:
        st.warning("Dose not verified. Use the product label.")
    if get("Cautions") and "RED ALERT" not in get("Cautions"):
        st.warning(get("Cautions"))
    banned = engine.banned_in(row["Treatment line"], row["Dose, route, days"], row["Your correction"])
    for drug, rule in banned.items():
        st.error(f"{drug.capitalize()} is prohibited for animal use in India: {rule}")
    if get("Your check").lower() != "correct":
        st.caption("You have not marked this row Correct in the sheet yet.")


def new_case(diseases, scores, store):
    n = st.session_state.setdefault("form_no", 0)   # a new number gives an empty form
    if "case_id" not in st.session_state:
        st.session_state["case_id"] = uuid.uuid4().hex[:8]
    if st.session_state.pop("just_saved", False):
        st.success("Case saved")

    left, right = st.columns(2)
    species = left.selectbox("Animal", ["Cow", "Buffalo", "Calf", "Buffalo calf", "Bull or bullock"], key=f"sp{n}")
    temp = right.number_input("Temperature (°F)", 90.0, 112.0, value=None, step=0.1, format="%.1f", key=f"t{n}")
    with st.expander("Age, weight, tag or village"):
        age = st.text_input("Age", key=f"age{n}")
        weight = st.number_input("Body weight (kg)", 1.0, 1500.0, value=None, step=5.0, key=f"w{n}")
        tag = st.text_input("Tag number or village", key=f"tag{n}")

    st.subheader("Signs")
    ticked = []
    for group, signs in engine.grouped_signs(scores).items():
        ticked += st.pills(group, signs, selection_mode="multi", key=f"{group}{n}") or []
    temp_sign = engine.temperature_sign(scores, temp)
    signs = ticked + ([temp_sign] if temp_sign else [])

    st.subheader("Likely diseases")
    alert = engine.anthrax_alert(signs)
    if alert:
        st.error("**Suspect anthrax. DO NOT open the carcass.** Keep people, dogs and other animals away. "
                 "Report immediately. Take the smear only with full protection.", icon="🚨")
    results = engine.rank(scores, signs)
    if temp is None:
        st.info("Enter the temperature for a better ranking.")
    if len(ticked) < 2:
        st.info("Tick at least 2 signs.")
        results = []
    elif not results:
        st.info("No disease in the table fits these signs well. Examine further.")
    close = engine.not_separated(results)
    if close:
        st.warning(f"Signs alone do not separate: {', '.join(close)}. Do the confirming tests.")

    shown = results[:max(5, len(close))]
    for i, r in enumerate(shown):
        with st.expander(f"{i + 1}. {r.disease} · {r.score} points", expanded=(i == 0 and not alert)):
            st.markdown("**Why:** " + ", ".join(r.reasons))
            if r.against:
                st.markdown("**Against:** " + ", ".join(r.against))
            show_disease(diseases.loc[r.disease])
    if shown:
        st.caption("The list covers only the diseases in your table. Points show how well the signs fit, "
                   "not the chance of the disease. You make the diagnosis.")

    with st.expander("Injection volume calculator"):
        st.caption("Type the dose and strength from the label of the product in your hand, in the same unit.")
        dose = st.number_input("Dose per kg (mg or units)", 0.0, value=None, format="%.3f", key=f"d{n}")
        strength = st.number_input("Strength per mL (mg or units)", 0.0, value=None, format="%.3f", key=f"s{n}")
        ml = engine.volume_ml(weight, dose, strength)
        if ml is not None:
            st.metric(f"Volume for {weight:g} kg", f"{ml:.1f} mL")
        else:
            st.caption("Needs the body weight above, the dose and the strength.")

    st.subheader("Save case")
    final = st.selectbox("Final diagnosis", [NOT_YET] + list(diseases.index) + [OTHER], key=f"f{n}")
    confirmed = st.text_input("Confirmed by (test or finding)", key=f"c{n}")
    given = st.text_area("Treatment given", key=f"g{n}")
    for drug, rule in engine.banned_in(given).items():
        st.error(f"{drug.capitalize()} is prohibited for animal use in India: {rule}")
    notes = st.text_area("Notes", key=f"no{n}")
    if st.button("Save case", type="primary", width="stretch"):
        if not signs:
            st.error("Enter the temperature or tick a sign first.")
            return
        case = dict(case_id=st.session_state["case_id"],
                    date=datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M"),
                    species=species, age=age, weight_kg=weight, tag_or_village=tag, temp_f=temp,
                    signs="; ".join(signs),
                    app_top_3="; ".join((["Anthrax alert"] if alert else []) +
                                        [f"{r.disease} ({r.score})" for r in results[:3]]),
                    final_diagnosis=final, confirmed_by=confirmed, treatment_given=given,
                    outcome="Under treatment" if given.strip() else "", notes=notes)
        try:
            storage.add_case(store, case)
        except storage.SaveError as err:
            st.error(str(err))
            return
        st.session_state["form_no"] = n + 1
        st.session_state["just_saved"] = True
        del st.session_state["case_id"]
        st.rerun()


def saved_cases(diseases, store):
    try:
        cases = store.load()
    except storage.SaveError as err:
        st.error(str(err))
        return
    if cases.empty:
        st.info("No cases saved yet.")
        return
    waiting = int((cases["final_diagnosis"] == NOT_YET).sum())
    a, b = st.columns(2)
    a.metric("Cases", len(cases))
    b.metric("Not confirmed yet", waiting)
    newest = cases.iloc[::-1]
    st.dataframe(newest[["date", "species", "tag_or_village", "temp_f", "app_top_3", "final_diagnosis", "outcome"]],
                 hide_index=True, width="stretch")
    st.download_button("Download all cases", cases.to_csv(index=False).encode("utf-8-sig"), "cases.csv", "text/csv")

    st.subheader("Update a case")
    rows = {r.case_id: r for r in newest.itertuples()}
    case_id = st.selectbox("Case", list(rows), format_func=lambda i: " · ".join(
        x for x in (rows[i].date, rows[i].species, rows[i].tag_or_village) if x))
    row = rows[case_id]
    st.caption(f"Signs: {row.signs}")
    options = [NOT_YET] + list(diseases.index) + [OTHER]
    if row.final_diagnosis and row.final_diagnosis not in options:
        options.append(row.final_diagnosis)
    outcomes = OUTCOMES if row.outcome in OUTCOMES else OUTCOMES + [row.outcome]
    with st.form(f"update{case_id}"):
        final = st.selectbox("Final diagnosis", options, index=options.index(row.final_diagnosis or NOT_YET))
        confirmed = st.text_input("Confirmed by", row.confirmed_by)
        given = st.text_area("Treatment given", row.treatment_given)
        outcome = st.selectbox("Outcome", outcomes, index=outcomes.index(row.outcome))
        notes = st.text_area("Notes", row.notes)
        if st.form_submit_button("Save changes", type="primary"):
            for drug, rule in engine.banned_in(given).items():
                st.error(f"{drug.capitalize()} is prohibited for animal use in India: {rule}")
            try:
                storage.update_case(store, case_id, dict(final_diagnosis=final, confirmed_by=confirmed,
                                                         treatment_given=given, outcome=outcome, notes=notes))
                st.success("Saved")
            except storage.SaveError as err:
                st.error(str(err))


check_password()
st.title("Vet case helper")
st.caption("Cattle and buffalo. Decision support for a veterinarian.")
try:
    diseases, scores = load_table(TABLE.stat().st_mtime)
except FileNotFoundError:
    st.error("disease_table.xlsx is missing from the app folder.")
    st.stop()
except engine.TableError as err:
    st.error(f"Please fix the disease table: {err}")
    st.stop()

store = get_store()
if not store.is_permanent:
    st.caption("Cases are saved on this computer only. On Streamlit Cloud, set the GitHub secrets or they will be lost.")
page = st.segmented_control("Page", ["New case", "Saved cases"], default="New case", label_visibility="collapsed")
if page == "Saved cases":
    saved_cases(diseases, store)
else:
    new_case(diseases, scores, store)
