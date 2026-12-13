import html
import streamlit as st
from src.state import active_sales
from src.ui import page_header, md_escape

page_header("Recommendations", "Practical next steps, based on your sales data.")
active_sales()
result = st.session_state.get("basket_result")
if result is None:
    st.html('<div class="bk-focus"><div><small>YOUR NEXT STEP</small><h2>Turn buying patterns into practical ideas</h2><p>Run Apriori analysis to find products that customers buy together.</p></div></div>')
    with st.container(key="panel_recommendation_start"):
        st.subheader("Find your first bundle opportunity", anchor=False)
        st.write("Analyze your baskets first. Suggestions will use the same support, confidence, and lift as your analysis results.")
        st.page_link("src/views/basket.py", label="Open Basket Analysis →")
    st.stop()
rules = result["rules"]
suggestions, seen = [], set()
for rule in rules.to_dict("records"):
    pair = frozenset(rule["antecedent"] + rule["consequent"])
    if pair not in seen:
        suggestions.append(rule)
        seen.add(pair)
st.html(f'<div class="bk-focus"><div><small>OPPORTUNITIES TO EXPLORE</small><h2>Small changes, backed by your basket data</h2><p>Start with a bundle or a shelf display. These are ideas to test, not guaranteed sales increases.</p></div><div class="bk-focus-count"><b>{len(suggestions)}</b><span>buying patterns</span></div></div>')
st.caption(f"Based on the last completed analysis · {len(result['orders'])} baskets · all orders in the active dataset")
if not suggestions:
    st.info("No positive associations met your thresholds. Adjust the settings in Basket Analysis.")
show_all = st.toggle(f"Show all {len(suggestions)} suggestions", key="show_all_suggestions") if len(suggestions) > 4 else True
limit = len(suggestions) if show_all else min(len(suggestions), 4)
st.caption(f"Showing {limit} of {len(suggestions)} distinct combinations. Reverse rules are grouped together.")
for offset in range(0, limit, 2):
    columns = st.columns(2, gap="medium")
    for card_index, (column, rule) in enumerate(zip(columns, suggestions[offset:min(offset+2, limit)]), start=offset):
        first, other = " + ".join(rule["antecedent"]), " + ".join(rule["consequent"])
        with column, st.container(key=f"panel_recommendation_{card_index}"):
            st.html('<div class="bk-eyebrow">✧ &nbsp; BUNDLE OPPORTUNITY</div>')
            st.subheader(md_escape(f"Consider testing {first} with {other}"), anchor=False)
            st.write(md_escape(f"{rule['confidence']:.0%} of baskets containing {first} also contained {other}."))
            st.html(f'<div class="bk-evidence"><b>Why this matters</b><br>These products appeared together in {rule["transactions"]} of {len(result["orders"])} analyzed baskets.</div>')
            st.caption(f"Rule confidence {rule['confidence']:.1%} · Support {rule['support']:.1%} · Lift {rule['lift']:.2f}×")
            st.progress(float(rule["confidence"]))
            with st.expander("View evidence and suggested next step"):
                st.write("Try placing these products near each other or testing a bundle. Check prices, margins, and stock before discounting.")
                st.write("Confidence describes recorded baskets, not the probability that this suggestion will succeed. Lift measures association, not revenue growth.")
            if st.button("View supporting rule →", key=f"supporting_rule_{card_index}", width="stretch"):
                st.session_state["focused_rule"] = (rule["antecedent"], rule["consequent"])
                st.session_state["basket_search"] = ""
                st.switch_page("src/views/basket.py")
with st.container(key="panel_pairs"):
    st.subheader("Products customers buy together", anchor=False)
    st.caption("Your strongest associations · ranked by lift")
    cards = []
    for rule in suggestions[:3]:
        names = html.escape(" + ".join(rule["antecedent"] + rule["consequent"]))
        cards.append(f'<div class="bk-pair"><strong>{names}</strong><p>{rule["transactions"]} shared baskets · {rule["support"]:.1%} of all baskets</p><div class="bk-track"><span style="width:{rule["support"] * 100:.2f}%;background:#207553"></span></div></div>')
    st.html('<div class="bk-pair-grid">' + "".join(cards) + '</div>')
st.page_link("src/views/basket.py", label="See all rules and analysis settings →")

