from pathlib import Path

import streamlit as st

import engine

TABLE = Path(__file__).parent / "disease_table.xlsx"

st.set_page_config(page_title="Vet case helper", page_icon="🐄", layout="centered")


@st.cache_data
def load_table(changed_at):
    return engine.load_table(TABLE)


def show_disease(row):
    get = lambda col: engine.text(row.get(col))
    if "RED ALERT" in get("Cautions"):
        st.error(get("Cautions"))
    if get("Your correction"):
        st.info(f"**Your correction:** {get('Your correction')}")
    st.success(f"**Treatment:** {get('Treatment line')}")
    if get("Dose, route, days"):
        st.success(f"**Dose:** {get('Dose, route, days')}")
    elif not get("Treatment line").lower().startswith(("no treatment", "no practical", "no satisfactory")):
        st.warning("Dose not verified. Use the product label.")
    if get("Cautions") and "RED ALERT" not in get("Cautions"):
        st.warning(get("Cautions"))
    if "NOT checked against" in get("Source check, 31 Dec 2026"):
        st.caption("Draft treatment: not checked against a source yet.")
    st.markdown(f"**Confirm by:** {get('Confirm by')}")
    banned = engine.banned_in(row["Treatment line"], row["Dose, route, days"], row["Your correction"])
    for drug, rule in banned.items():
        st.error(f"{drug.capitalize()} is prohibited for animal use in India: {rule}")
    with st.expander("Signs, temperature and source"):
        st.markdown(f"**Key signs:** {get('Key signs')}")
        st.markdown(f"**Also look for:** {get('Supporting signs and history')}")
        st.markdown(f"**Expected temperature:** {get('Temperature (°F)')}")
        if get("Source check, 31 Dec 2026"):
            st.caption(f"Source: {get('Source check, 31 Dec 2026')}")
        if get("Your check").lower() != "correct":
            st.caption("You have not marked this row Correct in the sheet yet.")


def look_up(diseases):
    name = st.selectbox("Know the disease? Pick it to see the treatment", sorted(diseases.index), index=None,
                        placeholder="Type or choose a disease", key="lookup")
    if name:
        with st.container(border=True):
            st.subheader(name)
            show_disease(diseases.loc[name])


def new_case(diseases, scores, groups):
    n = st.session_state.setdefault("form_no", 0)   # a new number gives an empty form

    left, right = st.columns(2)
    animal = left.selectbox("Animal", list(engine.ANIMALS), key=f"sp{n}")
    temp = right.number_input("Temperature (°F)", 90.0, 112.0, value=None, step=0.1, format="%.1f", key=f"t{n}")

    all_groups = engine.grouped_signs(groups)
    st.subheader("Main complaint")
    chosen = st.pills("Choose one or more. Only the related signs are shown.",
                      [g for g in all_groups if g != engine.ALWAYS_SHOWN], selection_mode="multi", key=f"mc{n}") or []
    st.subheader("Signs")
    ticked = []
    for group, signs in all_groups.items():
        if group != engine.ALWAYS_SHOWN and group not in chosen:
            continue
        ticked += st.pills(group, signs, selection_mode="multi", key=f"{group}{n}") or []
    temp_sign = engine.temperature_sign(scores, temp)
    signs = ticked + ([temp_sign] if temp_sign else [])

    st.subheader("Likely diseases")
    alert = engine.anthrax_alert(signs)
    if alert:
        st.error("**Suspect anthrax. DO NOT open the carcass.** Keep people, dogs and other animals away. "
                 "Report immediately. Take the smear only with full protection.", icon="🚨")
    results = engine.rank(scores, signs, engine.fits_animal(diseases, animal))
    if temp is None:
        st.info("Enter the temperature for a better ranking.")
    if not ticked:
        st.info("Tap the signs above. Likely diseases and their treatment will appear here.")
        results = []
    elif not results:
        st.info("No disease in the table fits these signs well. Examine further.")
    if len(ticked) == 1 and results:
        st.info("Only one sign is ticked. Add more signs for a reliable list.")
    close = engine.not_separated(results)
    if close:
        st.warning(f"Signs alone do not separate: {', '.join(close)}. Do the confirming tests.")

    shown = results[:min(8, max(5, len(close)))]
    urgent = [r.disease for r in shown if "RED ALERT" in engine.text(diseases.loc[r.disease, "Cautions"])]
    if urgent:
        st.error(f"**Rule these out first:** {', '.join(urgent)}. Their alerts are in the boxes below.")
    if shown:
        with st.container(border=True):
            st.markdown("#### Possible reasons")
            for i, r in enumerate(shown, 1):
                line = f"**{i}. {r.disease}** ({r.score} points)  \nFits: {', '.join(r.reasons)}"
                if r.against:
                    line += f"  \nAgainst: {', '.join(r.against)}"
                st.markdown(line)
        st.subheader("Treatment")
    for i, r in enumerate(shown, 1):
        with st.container(border=True):
            st.markdown(f"#### {i}. {r.disease}")
            show_disease(diseases.loc[r.disease])
    if shown:
        st.caption("The list covers only the diseases in your table. Points show how well the signs fit, "
                   "not the chance of the disease. You make the diagnosis.")

    with st.expander("Injection volume calculator"):
        st.caption("Type the dose and strength from the label of the product in your hand, in the same unit.")
        weight = st.number_input("Body weight (kg)", 1.0, 1500.0, value=None, step=5.0, key=f"w{n}")
        dose = st.number_input("Dose per kg (mg or units)", 0.0, value=None, format="%.3f", key=f"d{n}")
        strength = st.number_input("Strength per mL (mg or units)", 0.0, value=None, format="%.3f", key=f"s{n}")
        ml = engine.volume_ml(weight, dose, strength)
        if ml is not None:
            st.metric(f"Volume for {weight:g} kg", f"{ml:.1f} mL")
        else:
            st.caption("Needs the body weight, the dose and the strength.")

    if st.button("Clear and start a new case", width="stretch"):
        st.session_state["form_no"] = n + 1
        st.rerun()


st.title("Vet case helper")
st.caption("Cattle and buffalo. Decision support for a veterinarian. Nothing you enter is saved.")
try:
    diseases, scores, groups = load_table(TABLE.stat().st_mtime)
except FileNotFoundError:
    st.error("disease_table.xlsx is missing from the app folder.")
    st.stop()
except engine.TableError as err:
    st.error(f"Please fix the disease table: {err}")
    st.stop()

look_up(diseases)
st.divider()
new_case(diseases, scores, groups)
