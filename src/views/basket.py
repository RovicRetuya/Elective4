import html
import streamlit as st

from src.analytics import association_rules, baskets
from src.repository import get_model_configurations, get_user_model_preferences, log_activity, save_user_model_preferences
from src.state import ROLE_USER, active_name, active_sales, current_role, recall, remember, signed_in_user
from src.ui import explainer, finish_action, page_header

page_header("Market Basket Analysis", "See what customers buy together and what bundles you could try.")
explainer("Bundle ideas for your shop", "We turn repeated customer purchases into simple ideas. Check compatibility, margins, and stock before acting on them.", "*")


def _reset_apriori_preferences(owner: str, scope: str) -> None:
    save_user_model_preferences(owner, "apriori", None)
    for key in (f"rules_support_{scope}", f"rules_confidence_{scope}", f"rules_lift_{scope}", f"rules_max_length_{scope}", f"saved_rules_support_{scope}", f"saved_rules_confidence_{scope}", f"saved_rules_lift_{scope}", f"saved_rules_max_length_{scope}"):
        st.session_state.pop(key, None)
    finish_action("Apriori settings reset to Admin defaults.")


sales = active_sales()
apriori_defaults = get_model_configurations()["apriori"]
owner = signed_in_user()
scope = owner or "guest"
personal_apriori = get_user_model_preferences(owner)["apriori"] if current_role() == ROLE_USER else {}
support_default = round(personal_apriori.get("min_support", apriori_defaults["min_support"]) * 100)
confidence_default = round(personal_apriori.get("min_confidence", apriori_defaults["min_confidence"]) * 100)
lift_default = personal_apriori.get("min_lift", apriori_defaults["min_lift"])
max_length_default = personal_apriori.get("max_itemset_length", apriori_defaults["max_itemset_length"])

with st.expander("Analysis settings"):
    support_key, confidence_key, lift_key, length_key = (f"{key}_{scope}" for key in ("rules_support", "rules_confidence", "rules_lift", "rules_max_length"))
    support = st.slider("How common? Minimum support (%)", 1, 100, recall(f"rules_support_{scope}", support_default), key=support_key) / 100
    confidence = st.slider("How often together? Minimum confidence (%)", 1, 100, recall(f"rules_confidence_{scope}", confidence_default), key=confidence_key) / 100
    lift = st.number_input("Minimum association strength", min_value=1.0, max_value=100.0, value=float(recall(f"rules_lift_{scope}", lift_default)), step=0.1, key=lift_key)
    max_itemset_length = st.slider("Maximum products in a bundle", 2, 20, int(recall(f"rules_max_length_{scope}", max_length_default)), key=length_key)
    remember(f"rules_support_{scope}", round(support * 100))
    remember(f"rules_confidence_{scope}", round(confidence * 100))
    remember(f"rules_lift_{scope}", lift)
    remember(f"rules_max_length_{scope}", max_itemset_length)
    st.caption("Higher settings show fewer, stronger patterns. These results describe past purchases; they do not guarantee future sales.")
    if current_role() == ROLE_USER:
        confirm_apriori = st.checkbox("Are you sure you want to save these as your defaults?", key=f"confirm_apriori_{scope}_{support}_{confidence}_{lift}_{max_itemset_length}")
        if st.button("Save these as my defaults", disabled=not confirm_apriori, key=f"save_apriori_{scope}"):
            save_user_model_preferences(owner, "apriori", {"min_support": support, "min_confidence": confidence, "min_lift": lift, "max_itemset_length": max_itemset_length})
            st.success("Your Apriori defaults are saved to your account.")
        if personal_apriori:
            confirm_reset = st.checkbox("Are you sure you want to reset your Apriori defaults?", key=f"confirm_apriori_reset_{scope}")
            st.button("Reset to admin defaults", disabled=not confirm_reset, key=f"reset_apriori_{scope}", on_click=_reset_apriori_preferences, args=(owner, scope))

clicked = st.button("Run or refresh recommendations", type="primary", key="run_basket")
signature = (active_name(), support, confidence, lift, int(max_itemset_length))
if clicked or "basket_result" not in st.session_state:
    orders = baskets(sales)
    if len(orders) < 2:
        st.info("Upload sales history with at least two orders to see bundle recommendations.")
        st.stop()
    try:
        rules = association_rules(sales, support, confidence, lift, max_itemset_length=signature[4])
        log_activity(st.session_state.get("signed_in_user", "unknown"), "model_execution", "apriori", {"orders": len(orders), "support": support, "confidence": confidence, "lift": lift, "max_itemset_length": max_itemset_length})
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
