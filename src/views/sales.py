import html
import plotly.graph_objects as go
import streamlit as st
from src.analytics import category_revenue, filter_sales, previous_period, revenue_trend, sales_summary
from src.state import active_sales
from src.theme import CATEGORICAL, INDIGO
from src.ui import DATE, PESO, chart, page_header, peso, period_and_category_filter

page_header("Sales Overview", "A clear view of how your shop is performing.")
selection = period_and_category_filter(active_sales(), key="sales")
if selection is None:
    st.stop()
product_options = sorted(selection.dated["product_name"].dropna().astype(str).unique())
selected_products = st.multiselect(
    "Products",
    product_options,
    placeholder="All products",
    key="sales_products",
    help="Limit every Sales Overview metric and visualization to selected products.",
)
filtered = selection.sales if not selected_products else selection.sales[selection.sales["product_name"].isin(selected_products)]
summary = sales_summary(filtered)
prev_start, prev_end = previous_period(selection.start, selection.end)
previous = filter_sales(selection.dated, prev_start.date(), prev_end.date(), selection.category)
if selected_products:
    previous = previous[previous["product_name"].isin(selected_products)]
before = sales_summary(previous)

def change(key):
    if previous.empty or not before[key]:
        return None
    return f"{(summary[key] - before[key]) / before[key]:+.1%}"

comparison = f"vs {prev_start:%d %b} – {prev_end:%d %b %Y}" if not previous.empty else None
with st.container(horizontal=True, gap="medium", key="sales_metrics"):
    for label, key, value, help_text in [
        ("Revenue", "revenue", peso(summary["revenue"]), "Quantity × selling price in the selected period."),
        ("Orders", "orders", f"{summary['orders']:,}", "Distinct transactions, not line items."),
        ("Average order value", "average_order_value", peso(summary["average_order_value"]), "Revenue divided by the number of orders."),
        ("Units sold", "units", f"{summary['units']:,.0f}", "Total quantities sold, not the number of distinct products."),
    ]:
        st.metric(label, value, change(key), delta_description=comparison, help=help_text, width="stretch")
if previous.empty:
    st.caption("No comparison available: the preceding period has no recorded sales.")
if selection.category != "All categories":
    st.caption("Category filter active: order totals and average order value include only this category's sales.")
if selected_products:
    st.caption(f"Product filter active: {len(selected_products)} selected product(s).")
if filtered.empty:
    st.info("No sales in this period and category. Widen the dates or pick another category.")
    st.stop()

left, right = st.columns([2.2, 1], gap="medium")
trend = revenue_trend(filtered)
with left, st.container(key="panel_revenue"):
    st.subheader("Revenue over time", anchor=False)
    st.caption("Daily revenue from recorded sales · not a cumulative total")
    fig = go.Figure(go.Scatter(
        x=trend["sales_date"], y=trend["revenue"], mode="lines",
        line=dict(color=INDIGO, width=3), fill="tozeroy",
        fillcolor="rgba(32,117,83,0.12)",
        hovertemplate="%{x|%d %b %Y}<br>₱%{y:,.2f}<extra></extra>",
    ))
    fig.update_layout(height=310, showlegend=False)
    fig.update_yaxes(rangemode="tozero", tickprefix="₱", tickformat="~s")
    chart(fig)
with right, st.container(key="panel_categories"):
    st.subheader("Revenue by category", anchor=False)
    st.caption("Top categories in the selected period")
    categories = category_revenue(filtered)
    largest = categories.revenue.max()
    for i, row in categories.head(3).iterrows():
        st.html(f'<div class="bk-category"><div class="bk-category-label"><span>{html.escape(row.category)}</span><b>{peso(row.revenue)}</b></div><div class="bk-track"><span style="width:{row.revenue / largest * 100:.2f}%;background:{CATEGORICAL[i % len(CATEGORICAL)]}"></span></div></div>')
    if len(categories) > 3:
        with st.expander(f"Show all {len(categories)} categories"):
            for i, row in categories.iloc[3:].iterrows():
                st.html(f'<div class="bk-category"><div class="bk-category-label"><span>{html.escape(row.category)}</span><b>{peso(row.revenue)}</b></div><div class="bk-track"><span style="width:{row.revenue / largest * 100:.2f}%;background:{CATEGORICAL[i % len(CATEGORICAL)]}"></span></div></div>')
    st.caption("Bar lengths compare category revenue.")

products = filtered.groupby("product_name", as_index=False).agg(Revenue=("revenue", "sum"), Units=("quantity", "sum"))
products = products.sort_values("Revenue", ascending=False).head(8).sort_values("Revenue")
weekday_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
weekday = filtered.assign(_weekday=filtered["sales_date"].dt.dayofweek).groupby("_weekday", as_index=False).agg(Revenue=("revenue", "sum"))
weekday = weekday.set_index("_weekday").reindex(range(7), fill_value=0).reset_index()
weekday["Day"] = weekday["_weekday"].map(dict(enumerate(weekday_names)))
visual_left, visual_right = st.columns(2, gap="medium")
with visual_left, st.container(key="panel_top_products"):
    st.subheader("Top products", anchor=False)
    st.caption("Highest revenue in the selected period")
    product_fig = go.Figure(go.Bar(x=products["Revenue"], y=products["product_name"], orientation="h", marker_color="#207553", hovertemplate="%{y}<br>₱%{x:,.2f}<extra></extra>"))
    product_fig.update_layout(height=300, showlegend=False, margin=dict(l=8, r=12, t=8, b=8))
    product_fig.update_xaxes(tickprefix="₱", tickformat="~s", title=None)
    product_fig.update_yaxes(title=None)
    chart(product_fig)
with visual_right, st.container(key="panel_weekday"):
    st.subheader("Best days to sell", anchor=False)
    st.caption("Revenue by day of week")
    weekday_fig = go.Figure(go.Bar(x=weekday["Day"], y=weekday["Revenue"], marker_color="#e2a42f", hovertemplate="%{x}<br>₱%{y:,.2f}<extra></extra>"))
    weekday_fig.update_layout(height=300, showlegend=False, margin=dict(l=8, r=12, t=8, b=8))
    weekday_fig.update_yaxes(tickprefix="₱", tickformat="~s", title=None)
    weekday_fig.update_xaxes(title=None)
    chart(weekday_fig)

with st.container(key="panel_recent"):
    heading, action = st.columns([4, 1], vertical_alignment="center")
    with heading:
        st.subheader("Recent sales", anchor=False)
        st.caption("Your latest recorded transactions")
    with action:
        all_sales = st.toggle("View all sales", key="all_sales")
    orders = filtered.groupby("transaction_id").agg(
        Date=("sales_date", "max"), Units=("quantity", "sum"),
        Categories=("category", lambda x: ", ".join(sorted(set(x)))), Total=("revenue", "sum"),
    ).reset_index().rename(columns={"transaction_id": "Order"})
    orders = orders.sort_values(["Date", "Order"], ascending=False)
    st.dataframe(orders if all_sales else orders.head(5), hide_index=True, width="stretch",
                 column_config={"Date": DATE, "Total": PESO}, row_height=46)
with st.expander("How to read this overview"):
    st.write("Revenue is quantity × selling price. Orders counts distinct transaction IDs. Average order value is revenue divided by orders. Units sold counts quantities. Filters apply to every chart and metric.")
    if previous.empty:
        st.write("No comparison available: the preceding period has no recorded sales.")
    else:
        st.write(f"Percentage changes compare with {prev_start:%d %b %Y} – {prev_end:%d %b %Y}.")
    if selection.category != "All categories":
        st.write("With a category selected, order value counts only that category's revenue.")
    st.dataframe(trend.rename(columns={"sales_date": "Date", "revenue": "Revenue"}), hide_index=True, column_config={"Date": DATE, "Revenue": PESO})

