import html
import streamlit as st

from src.analytics import association_rules, baskets
from src.repository import get_model_configurations
from src.state import active_name, active_sales, recall, remember
from src.ui import explainer, page_header

page_header("Market Basket Analysis", "See what customers buy together and what bundles you could try.")
explainer("Bundle ideas for your shop", "We turn repeated customer purchases into simple ideas. Check compatibility, margins, and stock before acting on them.", "*")
sales = active_sales()
apriori_defaults = get_model_configurations()["apriori"]

with st.expander("Analysis settings"):
    support = st.slider("How common? Minimum support (%)", 1, 100, recall("rules_support", round(apriori_defaults["min_support"] * 100)), key="rules_support") / 100
    confidence = st.slider("How often together? Minimum confidence (%)", 1, 100, recall("rules_confidence", round(apriori_defaults["min_confidence"] * 100)), key="rules_confidence") / 100
    lift = st.number_input("Minimum association strength", min_value=1.0, value=recall("rules_lift", apriori_defaults["min_lift"]), step=0.1, key="rules_lift")
    remember("rules_support", round(support * 100))
    remember("rules_confidence", round(confidence * 100))
    remember("rules_lift", lift)
    st.caption("Higher settings show fewer, stronger patterns. These results describe past purchases; they do not guarantee future sales.")

clicked = st.button("Run or refresh recommendations", type="primary", key="run_basket")
signature = (active_name(), support, confidence, lift)
if clicked or "basket_result" not in st.session_state:
    orders = baskets(sales)
    if len(orders) < 2:
        st.info("Upload sales history with at least two orders to see bundle recommendations.")
        st.stop()
    try:
        rules = association_rules(sales, support, confidence, lift)
        st.session_state["basket_result"] = {"signature": signature, "rules": rules, "orders": orders}
    except (ValueError, MemoryError) as error:
        st.error(f"Analysis could not finish. Try higher settings. {error}")
        st.stop()

result = st.session_state["basket_result"]
if result["signature"] != signature:
    st.warning("Settings changed. Run or refresh recommendations to update the results.")
rules, orders = result["rules"], result["orders"]

with st.container(horizontal=True):
    st.metric("Orders reviewed", f"{len(orders):,}", width="stretch")
    st.metric("Products found", f"{len(set().union(*map(set, orders))):,}", width="stretch")
    st.metric("Bundle ideas", f"{len(rules):,}", width="stretch")
    st.metric("Multi-product orders", f"{sum(len(order) > 1 for order in orders):,}", width="stretch")

st.subheader("Bundle recommendations", anchor=False)
st.caption("Simple ideas based on repeated purchases. The explanation focuses on what a shop owner can do next.")
suggestions, seen = [], set()
for rule in rules.to_dict("records"):
    pair = frozenset(rule["antecedent"] + rule["consequent"])
    if pair not in seen:
        suggestions.append(rule)
        seen.add(pair)
if not suggestions:
    st.info("No bundle idea meets the current settings. Lower the limits or upload more multi-product orders.")
else:
    for offset in range(0, min(len(suggestions), 6), 2):
        columns = st.columns(2)
        for column, rule in zip(columns, suggestions[offset:offset + 2]):
            first = " + ".join(rule["antecedent"])
            other = " + ".join(rule["consequent"])
            with column:
                st.html(f'''<article class="bk-reco-card">
                    <div class="bk-reco-label">BUNDLE IDEA</div>
                    <h3>{html.escape(first)} <span>+</span> {html.escape(other)}</h3>
                    <p class="bk-reco-evidence"><strong>{rule['transactions']:,}</strong> orders contained both products.</p>
                    <p>Try displaying them together or testing a bundle. Check compatibility, margin, and stock first.</p>
                    <details><summary>Why this appeared</summary><p>When customers bought {html.escape(first)}, they also bought {html.escape(other)} in {rule['confidence']:.0%} of those orders.</p></details>
                </article>''')

st.divider()
st.subheader("Buying patterns", anchor=False)
st.caption("Detailed evidence behind the recommendations. Search for a product to narrow the list.")
search = st.text_input("Search products", placeholder="Search a product...", label_visibility="collapsed", key="basket_search")
shown = rules[rules.apply(lambda row: search.casefold() in " ".join(row.antecedent + row.consequent).casefold(), axis=1)] if search and not rules.empty else rules
if shown.empty:
    st.info("No matching buying patterns. Clear the search or adjust the analysis settings.")
else:
    table = shown.assign(**{"Starting products": shown.antecedent.map(" + ".join), "Associated products": shown.consequent.map(" + ".join), "Support (%)": shown.support * 100, "Confidence (%)": shown.confidence * 100})
    st.dataframe(table[["Starting products", "Associated products", "transactions", "Support (%)", "Confidence (%)", "lift"]], hide_index=True, width="stretch", column_config={"transactions": "Shared orders", "lift": st.column_config.NumberColumn("Association strength", format="%.2fx"), "Support (%)": st.column_config.NumberColumn(format="%.2f%%"), "Confidence (%)": st.column_config.NumberColumn(format="%.2f%%")})
    choices = list(shown.index)
    with st.expander("See the counts behind a pattern"):
        index = st.selectbox("Choose a pattern", choices, format_func=lambda i: " + ".join(shown.loc[i, "antecedent"]) + " -> " + " + ".join(shown.loc[i, "consequent"]))
        rule = shown.loc[index]
        starting = sum(set(rule.antecedent).issubset(order) for order in orders)
        st.write(f"{rule.transactions} of {len(orders)} orders contained both product groups. Of {starting} orders containing the starting products, {rule.confidence:.1%} also contained the associated products.")

with st.expander("How the evidence is calculated"):
    st.write("Each order is counted once. Support means how common the combination is. Confidence means how often the second product group appeared when the first group was present. Association strength compares that rate with what would be expected by chance. None of these measures guarantees a sale or technical compatibility.")
