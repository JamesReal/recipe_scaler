"""
Brewery Scale-Up Calculator  (metric, degrees Plato only)
Run with:  streamlit run brewery_scaleup.py

Scales a benchtop / pilot recipe to a production brew, accounting for efficiency,
evaporation, wort losses, grain absorption, packaging yield, hop utilisation and
yeast pitching. Every result has a "How this is calculated" panel showing the
formula with your live numbers substituted in.
"""
import math
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Brewery Scale-Up", page_icon="🍺", layout="wide")


# ================================================================ helpers
def plato_to_sg(p):
    """Wort density (kg/L ≈ SG). Only used for mass/volume maths and Tinseth."""
    return 1.0 + p / (258.6 - (p / 258.2) * 227.1)


def extract_kg(plato, volume_l):
    """kg of extract in a volume of wort: °P is % extract by weight."""
    return plato / 100.0 * plato_to_sg(plato) * volume_l


def plato_from_extract(extract, volume_l):
    """Invert extract_kg() by fixed-point iteration (density depends on °P)."""
    p = 10.0
    for _ in range(60):
        p = 100.0 * extract / (volume_l * plato_to_sg(p))
    return p


def tinseth_bigness(sg):
    return 1.65 * 0.000125 ** (sg - 1.0)


def tinseth_time(minutes):
    return (1.0 - math.exp(-0.04 * minutes)) / 4.15


def clean(df, required):
    return df.dropna(subset=required).reset_index(drop=True)


def brewhouse_volumes(v_ferm, trub, shrink_pct, boil_off_pct_hr, boil_min,
                      grain_kg, absorption, ratio, deadspace):
    """Work backwards from the volume wanted in the fermenter."""
    shrink = shrink_pct / 100.0
    v_cold_post = v_ferm + trub
    v_hot_post = v_cold_post / (1.0 - shrink)
    evap_frac = boil_off_pct_hr / 100.0 * boil_min / 60.0
    v_pre = v_hot_post / (1.0 - evap_frac)
    total_water = v_pre + grain_kg * absorption + deadspace
    mash_water = grain_kg * ratio
    return dict(v_cold_post=v_cold_post, v_hot_post=v_hot_post, v_pre=v_pre,
                evaporated=v_pre - v_hot_post, total_water=total_water,
                mash_water=mash_water, sparge=max(total_water - mash_water, 0.0),
                shrink=shrink, evap_frac=evap_frac)


def boil_gravities(og_plato, v):
    """Extract is conserved in the kettle, so pre-boil °P follows from volume."""
    ext = extract_kg(og_plato, v["v_cold_post"])
    pre = plato_from_extract(ext, v["v_pre"] * (1 - v["shrink"]))  # cold-equivalent
    return pre, (pre + og_plato) / 2.0, ext


# ================================================================ sidebar
st.title("🍺 Brewery Scale-Up Calculator")
st.caption("Benchtop → production. All gravities in °Plato. Open the "
           "“How this is calculated” panels to see each formula with your numbers.")

with st.sidebar:
    st.header("Benchtop system")
    b_vol = st.number_input("Volume into fermenter (L)", 1.0, 500.0, 20.0, 0.5)
    b_eff = st.number_input("Brewhouse efficiency (%)", 30.0, 100.0, 72.0, 0.5,
                            help="Extract that reaches the fermenter ÷ maximum extract in the grist.")
    b_boil_min = st.number_input("Boil time (min)", 15, 180, 60, 5, key="bbm")
    b_boil_off = st.number_input("Boil-off rate (% of pre-boil / hr)", 0.0, 30.0, 12.0, 0.5, key="bbo")
    b_shrink = st.number_input("Wort shrinkage on cooling (%)", 0.0, 8.0, 4.0, 0.5, key="bsh")
    b_trub = st.number_input("Kettle loss: trub/hops/deadspace (L)", 0.0, 50.0, 1.5, 0.25, key="btr")
    b_abs = st.number_input("Grain absorption (L/kg)", 0.5, 1.5, 1.0, 0.05, key="bab")
    b_ratio = st.number_input("Mash thickness (L/kg)", 1.5, 5.0, 3.0, 0.1, key="brt")
    b_dead = st.number_input("Mash/lauter deadspace (L)", 0.0, 50.0, 0.0, 0.5, key="bdd")

    st.divider()
    st.header("Production system")
    p_pack_hl = st.number_input("Target packaged volume (hL)", 0.5, 2000.0, 30.0, 0.5)
    p_ferm_loss = st.number_input("Fermentation/transfer loss (%)", 0.0, 20.0, 4.0, 0.5,
                                  help="Yeast, trub, blow-off, tank heel")
    p_pack_loss = st.number_input("Filtration/packaging loss (%)", 0.0, 20.0, 3.0, 0.5)
    p_eff = st.number_input("Brewhouse efficiency (%)", 30.0, 100.0, 82.0, 0.5, key="pef")
    p_boil_min = st.number_input("Boil time (min)", 15, 180, 60, 5, key="pbm")
    p_boil_off = st.number_input("Boil-off rate (% of pre-boil / hr)", 0.0, 30.0, 6.0, 0.5, key="pbo")
    p_shrink = st.number_input("Wort shrinkage on cooling (%)", 0.0, 8.0, 4.0, 0.5, key="psh")
    p_trub = st.number_input("Kettle loss: trub/hops/deadspace (L)", 0.0, 1000.0, 120.0, 5.0, key="ptr")
    p_abs = st.number_input("Grain absorption (L/kg)", 0.5, 1.5, 0.9, 0.05, key="pab")
    p_ratio = st.number_input("Mash thickness (L/kg)", 1.5, 5.0, 2.8, 0.1, key="prt")
    p_dead = st.number_input("Mash/lauter deadspace (L)", 0.0, 500.0, 80.0, 5.0, key="pdd")

    with st.expander("Vessel capacities (optional checks)"):
        cap_kettle = st.number_input("Kettle max working volume (hL)", 0.0, 2000.0, 45.0, 1.0)
        cap_mash = st.number_input("Mash tun max grist (kg)", 0.0, 20000.0, 900.0, 25.0)
        cap_ferm = st.number_input("Fermenter max working volume (hL)", 0.0, 2000.0, 40.0, 1.0)

    st.divider()
    st.header("Scaling options")
    og_mode = st.radio("Target gravity", ["Same as benchtop", "Override (°P)"], horizontal=True)
    og_override = st.number_input("Override OG (°P)", 5.0, 30.0, 12.0, 0.1,
                                  disabled=(og_mode == "Same as benchtop"))
    hop_mode = st.radio("Boil hop scaling", ["Match IBU (Tinseth)", "Linear by volume"])
    util_adj = st.slider("Production hop utilisation vs. bench (%)", 60, 130, 100,
                         help="Calibrate from lab IBU after your first production brews.")
    dry_adj = st.slider("Whirlpool / dry-hop rate vs. bench g/L (%)", 50, 130, 100,
                        help="Dry-hop rates often need lowering on large tanks.")
    st.subheader("Yeast")
    pitch_rate = st.number_input("Pitch rate (M cells/mL/°P)", 0.25, 2.0, 0.75, 0.05,
                                 help="~0.75 ales, ~1.5 lagers")
    slurry_dens = st.number_input("Slurry density (billion cells/mL)", 0.2, 3.0, 1.0, 0.1)


# ================================================================ inputs
st.subheader("1 · Benchtop recipe")
c1, c2 = st.columns(2)
with c1:
    st.markdown("**Grain bill.** Extract = fine-grind as-is yield from the malt spec sheet "
                "(base malts ≈ 78–82 %, crystal ≈ 72–76 %).")
    grains_in = st.data_editor(
        pd.DataFrame({"Grain": ["Pale malt", "Munich malt", "Carapils"],
                      "kg": [4.2, 0.5, 0.3],
                      "Extract (% as-is)": [80.0, 78.0, 72.0]}),
        num_rows="dynamic", use_container_width=True, key="grains")
with c2:
    st.markdown("**Hops.** Leave *Prod AA %* blank to use the bench AA %.")
    hops_in = st.data_editor(
        pd.DataFrame({"Hop": ["Magnum", "Citra", "Citra", "Citra"],
                      "Use": ["Boil", "Boil", "Whirlpool", "Dry hop"],
                      "g": [25.0, 15.0, 30.0, 60.0],
                      "AA %": [12.0, 12.0, 12.0, 12.0],
                      "Prod AA %": [None, None, None, None],
                      "Boil min": [60, 10, 0, 0]}),
        column_config={"Use": st.column_config.SelectboxColumn(options=["Boil", "Whirlpool", "Dry hop"])},
        num_rows="dynamic", use_container_width=True, key="hops")

st.markdown("**Other additions.** *Basis* decides how each one scales.")
others_in = st.data_editor(
    pd.DataFrame({"Item": ["Gypsum", "Calcium chloride", "Kettle fining"],
                  "Amount": [6.0, 4.0, 1.0],
                  "Unit": ["g", "g", "tablet"],
                  "Basis": ["Total water", "Total water", "Fermenter volume"]}),
    column_config={"Basis": st.column_config.SelectboxColumn(
        options=["Total water", "Fermenter volume", "Fixed"])},
    num_rows="dynamic", use_container_width=True, key="others")

grains = clean(grains_in, ["Grain", "kg", "Extract (% as-is)"])
hops = clean(hops_in, ["Hop", "Use", "g", "AA %"])
others = clean(others_in, ["Item", "Amount", "Basis"])

if grains.empty or grains["kg"].sum() <= 0:
    st.warning("Enter at least one grain with a weight.")
    st.stop()

# ================================================================ calculations
# --- volume chain
p_vol = p_pack_hl * 100.0 / ((1 - p_ferm_loss / 100) * (1 - p_pack_loss / 100))
scale = p_vol / b_vol

# --- gravity / extract / grain
grains["Max extract kg"] = grains["kg"] * grains["Extract (% as-is)"] / 100
b_max_ext = grains["Max extract kg"].sum()
b_ext_ferm = b_max_ext * b_eff / 100                  # extract reaching bench fermenter
b_og = plato_from_extract(b_ext_ferm, b_vol)
p_og = b_og if og_mode == "Same as benchtop" else og_override
p_ext_ferm = extract_kg(p_og, p_vol)                   # extract needed in prod fermenter
p_max_ext = p_ext_ferm / (p_eff / 100)                 # extract that must be in the grist
grain_factor = p_max_ext / b_max_ext
grains["Prod kg"] = grains["kg"] * grain_factor
grains["% of bill"] = grains["kg"] / grains["kg"].sum() * 100
b_grain_kg, p_grain_kg = grains["kg"].sum(), grains["Prod kg"].sum()

# --- water
bv = brewhouse_volumes(b_vol, b_trub, b_shrink, b_boil_off, b_boil_min, b_grain_kg, b_abs, b_ratio, b_dead)
pv = brewhouse_volumes(p_vol, p_trub, p_shrink, p_boil_off, p_boil_min, p_grain_kg, p_abs, p_ratio, p_dead)
b_pre, b_avg, b_kext = boil_gravities(b_og, bv)
p_pre, p_avg, p_kext = boil_gravities(p_og, pv)
b_big = tinseth_bigness(plato_to_sg(b_avg))
p_big = tinseth_bigness(plato_to_sg(p_avg))

# --- hops
rows, b_ibu, p_ibu = [], 0.0, 0.0
for _, h in hops.iterrows():
    aa_b = h["AA %"]
    aa_p = h["Prod AA %"] if pd.notna(h["Prod AA %"]) else aa_b
    t = float(h["Boil min"]) if pd.notna(h["Boil min"]) else 0.0
    if h["Use"] == "Boil":
        tf = tinseth_time(t)
        b_ibu += h["g"] * aa_b * 10 / bv["v_cold_post"] * b_big * tf
        if hop_mode.startswith("Match"):
            g_p = (h["g"] * (pv["v_cold_post"] / bv["v_cold_post"]) * (b_big / p_big)
                   * (aa_b / aa_p) * (100 / util_adj))
        else:
            g_p = h["g"] * scale * (aa_b / aa_p)
        p_ibu += g_p * aa_p * 10 / pv["v_cold_post"] * p_big * tf * (util_adj / 100)
    else:
        g_p = h["g"] * scale * (aa_b / aa_p) * dry_adj / 100
    rows.append({"Hop": h["Hop"], "Use": h["Use"], "Boil min": t, "Bench g": h["g"],
                 "Bench g/L": h["g"] / b_vol, "Prod kg": g_p / 1000, "Prod g/hL": g_p / (p_vol / 100)})
hop_out = pd.DataFrame(rows)

# --- other additions
o_rows = []
for _, o in others.iterrows():
    f = {"Total water": pv["total_water"] / bv["total_water"],
         "Fermenter volume": scale, "Fixed": 1.0}[o["Basis"]]
    o_rows.append({"Item": o["Item"], "Bench": o["Amount"], "Unit": o["Unit"],
                   "Basis": o["Basis"], "Production": o["Amount"] * f})
others_out = pd.DataFrame(o_rows)

# --- yeast
b_cells = pitch_rate * b_vol * 1000 * b_og / 1000      # billion cells (M/mL * mL = M; /1000 = B)
p_cells = pitch_rate * p_vol * 1000 * p_og / 1000
p_slurry_L = p_cells / slurry_dens / 1000
b_slurry_mL = b_cells / slurry_dens

# ================================================================ results
st.subheader("2 · Scaled production recipe")
m = st.columns(5)
m[0].metric("Scale factor", f"{scale:,.1f}×")
m[1].metric("Into fermenter", f"{p_vol/100:,.1f} hL", f"{p_pack_hl:,.1f} hL packaged", delta_color="off")
m[2].metric("Original gravity", f"{p_og:.1f} °P", f"bench {b_og:.1f} °P", delta_color="off")
m[3].metric("Grist", f"{p_grain_kg:,.0f} kg", f"{grain_factor/scale:.2f}× per-litre vs bench", delta_color="off")
m[4].metric("IBU (boil hops)", f"{p_ibu:.0f}", f"bench {b_ibu:.0f}", delta_color="off")

with st.expander("How the whole scale-up works (read first)"):
    st.markdown(f"""
The app converts the recipe in five steps, always working **from the finished beer backwards**:

1. **Volume.** Packaged beer → fermenter → knockout → end of boil → start of boil → total water.
2. **Extract.** The wort in the fermenter must contain a fixed *mass* of sugar to hit the target °P.
   Dividing by efficiency gives the extract the grist must hold, which sets the grain weight.
3. **Water.** Boil-off, shrinkage, grain absorption and deadspace set how much water you need.
4. **Hops.** Boil hops are rescaled so IBU matches, because utilisation depends on boil gravity and volume
   (both change at scale). Whirlpool and dry hops scale by volume.
5. **Yeast and additions.** Pitch rate × volume × °P; salts and finings scale by their chosen basis.

Why not just multiply everything by **{scale:,.1f}×**? Because efficiency, evaporation percentage, fixed
losses (deadspace, trub) and hop utilisation are *not* linear with scale. Grain changes by
**{grain_factor:,.2f}×** and total water by **{pv['total_water']/bv['total_water']:,.2f}×** compared with a straight
**{scale:,.1f}×**.
""")

if abs(grain_factor / scale - 1) > 0.001:
    st.info(f"Grain per litre changes by **{(grain_factor/scale-1)*100:+.1f}%** versus a straight volume scale "
            f"(efficiency {b_eff:.0f}% → {p_eff:.0f}%"
            + ("" if og_mode == "Same as benchtop" else f", OG {b_og:.1f} → {p_og:.1f} °P") + ").")

tab1, tab2, tab3, tab4 = st.tabs(["Grain & additions", "Hops & yeast", "Water & evaporation", "Yield"])

# ---------------------------------------------------------------- tab 1
with tab1:
    show = grains[["Grain", "% of bill", "kg", "Prod kg"]].rename(columns={"kg": "Bench kg"})
    st.dataframe(show.style.format({"% of bill": "{:.1f}", "Bench kg": "{:.2f}", "Prod kg": "{:,.1f}"}),
                 use_container_width=True, hide_index=True)
    st.markdown("**Other additions**")
    st.dataframe(others_out.style.format({"Bench": "{:.2f}", "Production": "{:,.1f}"}),
                 use_container_width=True, hide_index=True)

    with st.expander("How this is calculated: grain and efficiency"):
        st.markdown(f"""
**Extract mass is the bridge between systems.** °Plato is % sugar by weight, so the kg of extract in wort is

`extract (kg) = °P ÷ 100 × density (kg/L) × volume (L)`

**Benchtop.** The grist's maximum extract is Σ(kg × as-is yield %) = **{b_max_ext:.2f} kg**. At
{b_eff:.0f}% efficiency, **{b_ext_ferm:.2f} kg** reaches the {b_vol:.0f} L fermenter. That corresponds to
**{b_og:.2f} °P** (density solved iteratively because it depends on °P).

**Production.** For a target of **{p_og:.2f} °P** in {p_vol:,.0f} L, the fermenter needs
**{p_ext_ferm:,.1f} kg** of extract. At {p_eff:.0f}% efficiency the grist must hold
{p_ext_ferm:,.1f} ÷ {p_eff/100:.2f} = **{p_max_ext:,.1f} kg** of extract.

**Grain factor** = {p_max_ext:,.1f} ÷ {b_max_ext:.2f} = **{grain_factor:,.2f}×**, applied to every malt so the
grain percentages stay identical. A straight volume scale would give {scale:,.2f}×; the difference is entirely
efficiency (and any OG override).

**Other additions.** *Total water* items scale with total liquor (**{pv['total_water']/bv['total_water']:,.2f}×**),
*Fermenter volume* items with batch size (**{scale:,.2f}×**), *Fixed* items do not change.
""")

# ---------------------------------------------------------------- tab 2
with tab2:
    st.dataframe(hop_out.style.format({"Boil min": "{:.0f}", "Bench g": "{:.1f}", "Bench g/L": "{:.2f}",
                                       "Prod kg": "{:.2f}", "Prod g/hL": "{:.0f}"}),
                 use_container_width=True, hide_index=True)
    st.caption("IBU counts boil additions only. Whirlpool/dry-hop bitterness is not included.")
    y1, y2, y3 = st.columns(3)
    y1.metric("Production cells needed", f"{p_cells:,.0f} B")
    y2.metric("Slurry to pitch", f"{p_slurry_L:,.1f} L")
    y3.metric("Bench slurry (ref.)", f"{b_slurry_mL:,.1f} mL")

    with st.expander("How this is calculated: hops (Tinseth) and yeast"):
        st.markdown(f"""
**Tinseth IBU** = α-acid (mg/L) × bigness × time factor

- α-acid mg/L = grams × AA% × 10 ÷ knockout volume (L)
- bigness = 1.65 × 0.000125^(SG − 1), where SG comes from the **average boil gravity** (mean of pre-boil and
  final °P, converted to density only for this formula)
- time factor = (1 − e^(−0.04 × minutes)) ÷ 4.15

**Why hop weights don't scale linearly.** Average boil gravity is **{b_avg:.1f} °P** on the bench and
**{p_avg:.1f} °P** in production (different boil-off), giving bigness **{b_big:.3f}** vs **{p_big:.3f}**.
Higher-gravity boils extract less bitterness, so production boil hops are multiplied by

`(V_prod ÷ V_bench) × (bigness_bench ÷ bigness_prod) × (AA_bench ÷ AA_prod) × (100 ÷ utilisation %)`

= **{pv['v_cold_post']/bv['v_cold_post']:.2f} × {b_big/p_big:.3f}** (AA and utilisation adjustments applied per hop).
Bench boil hops calculate to **{b_ibu:.1f} IBU**; the scaled production recipe to **{p_ibu:.1f} IBU**.
In *Linear by volume* mode this correction is skipped.

**Whirlpool / dry hop** = bench g/L × production volume × your rate adjustment ({dry_adj}%), corrected for any
AA difference.

**Yeast.** Cells = pitch rate × volume (mL) × °P = {pitch_rate} M/mL/°P × {p_vol*1000:,.0f} mL × {p_og:.1f} °P
= **{p_cells:,.0f} billion**. Slurry volume = cells ÷ {slurry_dens} billion/mL.
""")

# ---------------------------------------------------------------- tab 3
with tab3:
    w = pd.DataFrame({
        "": ["Mash water (L)", "Sparge water (L)", "Total water (L)", "Pre-boil volume, hot (L)",
             "Evaporated during boil (L)", "Post-boil volume, hot (L)", "Knockout volume, cold (L)",
             "Pre-boil gravity (°P)", "Average boil gravity (°P)", "Mash thickness (L/kg)", "Boil-off (L/hr)"],
        "Benchtop": [bv["mash_water"], bv["sparge"], bv["total_water"], bv["v_pre"], bv["evaporated"],
                     bv["v_hot_post"], bv["v_cold_post"], b_pre, b_avg, b_ratio,
                     bv["evaporated"] / (b_boil_min / 60)],
        "Production": [pv["mash_water"], pv["sparge"], pv["total_water"], pv["v_pre"], pv["evaporated"],
                       pv["v_hot_post"], pv["v_cold_post"], p_pre, p_avg, p_ratio,
                       pv["evaporated"] / (p_boil_min / 60)],
    })
    st.dataframe(w.style.format({"Benchtop": "{:,.1f}", "Production": "{:,.1f}"}),
                 use_container_width=True, hide_index=True)

    with st.expander("How this is calculated: water and evaporation"):
        st.markdown(f"""
Working backwards from the fermenter (production numbers shown, bench in the table):

1. **Knockout (cold)** = fermenter volume + kettle loss = {p_vol:,.0f} + {p_trub:,.0f} = **{pv['v_cold_post']:,.0f} L**
2. **End of boil (hot)** = knockout ÷ (1 − shrinkage) = {pv['v_cold_post']:,.0f} ÷ {1-pv['shrink']:.2f}
   = **{pv['v_hot_post']:,.0f} L** (hot wort is ~{p_shrink:.0f}% larger than cold)
3. **Pre-boil (hot)** = end of boil ÷ (1 − boil-off × hours) = {pv['v_hot_post']:,.0f} ÷ {1-pv['evap_frac']:.3f}
   = **{pv['v_pre']:,.0f} L**. Evaporation is {p_boil_off:.1f}%/hr × {p_boil_min/60:.1f} h
   = {pv['evap_frac']*100:.1f}% of pre-boil volume.
4. **Total water** = pre-boil + grain × absorption + deadspace
   = {pv['v_pre']:,.0f} + {p_grain_kg:,.0f} × {p_abs} + {p_dead:,.0f} = **{pv['total_water']:,.0f} L**
5. **Mash water** = grain × thickness = {p_grain_kg:,.0f} × {p_ratio} = **{pv['mash_water']:,.0f} L**;
   **sparge** = total − mash = **{pv['sparge']:,.0f} L**

**Gravity through the kettle.** Boiling removes water, not sugar, so extract is conserved:
{p_kext:,.1f} kg of extract sits in {pv['v_pre']*(1-pv['shrink']):,.0f} L (cold-equivalent) pre-boil, which is
**{p_pre:.1f} °P**, and concentrates to **{p_og:.1f} °P** at knockout. This is the number to check against your
pre-boil refractometer reading.

**Evaporation matters at scale because** the bench boils off {b_boil_off:.0f}%/hr and production
{p_boil_off:.0f}%/hr. The bench must therefore collect proportionally more pre-boil wort, so its first-runnings
gravity is lower relative to final OG ({b_pre:.1f} → {b_og:.1f} °P vs {p_pre:.1f} → {p_og:.1f} °P).
""")

# ---------------------------------------------------------------- tab 4
with tab4:
    stages = pd.DataFrame({
        "Stage": ["1 Total water", "2 Pre-boil (hot)", "3 Post-boil (hot)", "4 Knockout (cold)",
                  "5 Into fermenter", "6 Packaged"],
        "Litres": [pv["total_water"], pv["v_pre"], pv["v_hot_post"], pv["v_cold_post"], p_vol, p_pack_hl * 100]})
    stages["% of total water"] = stages["Litres"] / pv["total_water"] * 100
    st.bar_chart(stages.set_index("Stage")["Litres"])
    st.dataframe(stages.style.format({"Litres": "{:,.0f}", "% of total water": "{:.1f}"}),
                 use_container_width=True, hide_index=True)
    st.metric("Overall water-to-package yield", f"{stages['% of total water'].iloc[-1]:.1f}%")

    with st.expander("How this is calculated: yield"):
        st.markdown(f"""
The target is *packaged* volume, so losses are removed in reverse:

`fermenter volume = packaged ÷ [(1 − fermentation loss) × (1 − packaging loss)]`
= {p_pack_hl*100:,.0f} ÷ [{1-p_ferm_loss/100:.2f} × {1-p_pack_loss/100:.2f}] = **{p_vol:,.0f} L**

Each row of the table is one step in that chain. The final percentage shows how much of your liquor ends up
as sellable beer, which is the number to track against real brew data to tune the loss inputs.
""")

# ---------------------------------------------------------------- capacity checks
for cond, msg in [
    (cap_kettle and pv["v_pre"] / 100 > cap_kettle,
     f"Pre-boil volume {pv['v_pre']/100:.1f} hL exceeds kettle capacity {cap_kettle:.1f} hL."),
    (cap_mash and p_grain_kg > cap_mash, f"Grist {p_grain_kg:,.0f} kg exceeds mash tun capacity {cap_mash:,.0f} kg."),
    (cap_ferm and p_vol / 100 > cap_ferm, f"Fermenter fill {p_vol/100:.1f} hL exceeds capacity {cap_ferm:.1f} hL."),
]:
    if cond:
        st.error("⚠️ " + msg)

# ================================================================ export
st.subheader("3 · Brew sheet export")
cols = ["Type", "Item", "Bench", "Production", "Unit"]
sheet = pd.concat([
    grains.assign(Type="Grain", Item=grains["Grain"], Bench=grains["kg"],
                  Production=grains["Prod kg"], Unit="kg")[cols],
    hop_out.assign(Type="Hop", Item=hop_out["Hop"] + " (" + hop_out["Use"] + ")",
                   Bench=hop_out["Bench g"] / 1000, Production=hop_out["Prod kg"], Unit="kg")[cols],
    others_out.assign(Type="Addition", Item=others_out["Item"])[cols],
], ignore_index=True)
st.download_button("Download brew sheet (CSV)", sheet.to_csv(index=False).encode(),
                   "production_brew_sheet.csv", "text/csv")
