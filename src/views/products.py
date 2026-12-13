import html
import streamlit as st
from src.analytics import SLOW_MOVER_MAX_UNITS, SLOW_MOVER_MIN_DAYS, flag_slow_movers, product_table, rank_products
from src.state import active_sales
from src.ui import COUNT, DATE, PESO, md_escape, page_header, peso, period_and_category_filter

page_header("Product Analysis", "See which products are driving your business forward.")
selection = period_and_category_filter(active_sales(), key="products")
if selection is None:
    st.stop()
if selection.sales.empty:
    st.info("No sales in this period and category. Widen the dates or pick another category.")
    st.stop()
performance = product_table(selection.sales, as_of=selection.end)
performance["slow_mover"] = flag_slow_movers(performance)
left, right = st.columns([3.6, 1], gap="medium")
with left, st.container(key="panel_product_ranking"):
    header, export = st.columns([4, 1], vertical_alignment="center")
    with header:
        st.subheader("Product ranking", anchor=False)
        st.caption(f"Performance for {selection.start:%d %b} – {selection.end:%d %b %Y}")
    with export:
        st.download_button("Export", performance.to_csv(index=False).encode(), "product_rankings.csv", "text/csv", icon=":material/download:")
    search_area, sort_area = st.columns([2, 1])
    with search_area:
        search = st.text_input("Search product or SKU", placeholder="Search product or SKU…", label_visibility="collapsed")
    with sort_area:
        ranking = st.segmented_control("Rank by", ["Revenue", "Units sold"], default="Revenue", key="product_ranking", required=True, label_visibility="collapsed")
    ranked = rank_products(performance, "revenue" if ranking == "Revenue" else "units")
    shown = ranked[ranked.product_name.str.contains(search, case=False, regex=False) | ranked.product_id.str.contains(search, case=False, regex=False)]
    table = shown.assign(share=shown.revenue / performance.revenue.sum() * 100,
                         status=shown.slow_mover.map({True:"Slow mover", False:"Selling"}))
    # A row index belongs to this exact ordering/filter, not a previous table.
    scope = tuple(shown.product_id)
    if st.session_state.get("product_table_scope") != scope:
        st.session_state["product_table_scope"] = scope
        st.session_state["product_table_version"] = st.session_state.get("product_table_version", 0) + 1
        st.session_state["last_selected_product_row"] = None
    event = st.dataframe(
        table[["product_name", "product_id", "units", "revenue", "share", "orders", "status"]].rename(columns={
            "product_name":"Product", "product_id":"SKU", "units":"Units", "revenue":"Revenue", "share":"Share (%)", "orders":"Orders", "status":"Sales activity"}),
        column_config={"Revenue":PESO, "Units":COUNT, "Share (%)":st.column_config.NumberColumn(format="%.1f%%")},
        hide_index=True, width="stretch", row_height=54, height=440, on_select="rerun", selection_mode="single-row",
        key=f"ranking_table_{st.session_state['product_table_version']}",
    )
    st.caption("Select a row to see product details. Sales activity does not describe stock on hand.")
    if shown.empty:
        st.info("No products match your search. Try a shorter name or clear the search.")
    names = dict(zip(ranked.product_id, ranked.product_name))
    if event.selection.rows and event.selection.rows[0] < len(shown):
        row_product = shown.iloc[event.selection.rows[0]].product_id
        if st.session_state.get("last_selected_product_row") != row_product:
            st.session_state["product_detail"] = row_product
        st.session_state["last_selected_product_row"] = row_product
    else:
        st.session_state["last_selected_product_row"] = None
with right, st.container(key="panel_product_detail"):
    st.html('<div class="bk-upload-icon" style="margin:0 0 20px;width:48px;height:48px;font-size:24px">◇</div><div class="bk-eyebrow">PRODUCT DETAIL</div>')
    selected = st.selectbox("Selected product", list(names), format_func=names.get, key="product_detail")
    product = ranked.set_index("product_id").loc[selected]
    st.subheader(md_escape(product.product_name), anchor=False)
    st.caption(f"{selected} · {product.category}")
    values = [("Units sold",f"{product.units:,.0f}"),("Revenue",peso(product.revenue)),
              ("Revenue share",f"{product.revenue / performance.revenue.sum():.1%}"),("Orders",f"{product.orders:,}")]
    st.html('<div class="bk-detail-grid">' + "".join(f'<div><small>{label}</small><b>{value}</b></div>' for label,value in values) + '</div>')
    st.caption(f"Last sold: {product.last_sale:%d %b %Y}")
    st.html(f'<div class="bk-evidence"><b>{"Needs attention" if product.slow_mover else "Sales snapshot"}</b><br>{int(product.orders)} orders included this product in the selected period.</div>')
    st.page_link("src/views/basket.py", label="Explore buying patterns →")
slow = ranked[ranked.slow_mover]
st.html(f'<div class="bk-slow"><div><div class="bk-eyebrow">NEEDS YOUR ATTENTION</div><strong>Slow movers</strong><p>{len(slow)} products had low sales volume or a long gap since their last sale.</p></div><p>{html.escape(" · ".join(slow.product_name.head(3))) if not slow.empty else "No products flagged in this period."}</p></div>')
with st.expander(f"See slow movers and how they are identified ({len(slow)})"):
    st.write(f"Products with {SLOW_MOVER_MAX_UNITS} or fewer units sold in this period, or no sale in its last {SLOW_MOVER_MIN_DAYS} days. Only products with recorded sales in the selected period are listed. These are sales signals, not inventory levels.")
    st.dataframe(slow[["product_name","units","last_sale","days_since_sale"]], hide_index=True, width="stretch")
with st.expander("How to use product analysis"):
    st.write("Rank by revenue or units sold, search for a product, then select its row to inspect it. Revenue share is the product's portion of revenue in the selected period and category. Check Basket Analysis for evidence before proposing bundles.")

