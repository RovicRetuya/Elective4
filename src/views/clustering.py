import hashlib

import pandas as pd
import plotly.express as px
import streamlit as st
from plotly.subplots import make_subplots
import plotly.graph_objects as go

from src.analytics import CLUSTER_FEATURES, NOISE_LABEL, cluster_products, describe_product_groups, elbow_table, max_clusters, product_table
from src.repository import get_model_configurations, get_user_model_preferences, log_activity, save_user_model_preferences
from src.state import ROLE_USER, active_sales, current_role, recall, remember, signed_in_user
from src.theme import CATEGORICAL, MUTED
from src.ui import COUNT, PESO, chart, finish_action, md_escape, page_header

is_user = current_role() == ROLE_USER
page_header(
    "Product groups" if is_user else "Product Clustering",
    "See which products have sold in similar ways." if is_user
    else "Products grouped by how they sell: volume, revenue, order frequency, price, and recency.",
)
if is_user:
    st.info("Think of this as sorting your products into groups based on past sales. Products in the same group have sold in similar ways. Use the summaries below to spot which products sell often, which bring in more revenue, and which may need a closer look. These groups describe past sales; they do not predict future sales.")


def _reset_clustering_preferences(owner: str, scope: str) -> None:
    save_user_model_preferences(owner, "kmeans", None)
    save_user_model_preferences(owner, "dbscan", None)
    for key in (f"cluster_algorithm_{scope}", f"cluster_k_{scope}", f"cluster_seed_{scope}", f"cluster_eps_{scope}", f"cluster_min_samples_{scope}", f"saved_kmeans_k_{scope}"):
        st.session_state.pop(key, None)
    finish_action("Clustering settings reset to Admin defaults.")


sales = active_sales()
n_products = len(product_table(sales))
if n_products < 3:
    st.info("Upload sales data with at least three different products to see product groups." if is_user
            else "Clustering needs at least three distinct products. Upload a dataset with more products.")
    st.stop()

upper = max_clusters(n_products)
cluster_defaults = get_model_configurations()
owner = signed_in_user()
scope = owner or "guest"
personal_preferences = get_user_model_preferences(owner) if is_user else {"kmeans": {}, "dbscan": {}}
kmeans_preferences = personal_preferences["kmeans"]
dbscan_preferences = personal_preferences["dbscan"]
with st.container(key="panel_cluster_settings"):
    algorithm = "K-means" if is_user else st.selectbox("Algorithm", ["K-means", "DBSCAN"], key=f"cluster_algorithm_{scope}")
    if algorithm == "K-means":
        configured_k = int(kmeans_preferences.get("clusters", cluster_defaults["kmeans"]["clusters"]))
        default_k = min(recall(f"kmeans_k_{scope}", configured_k), upper)
        if is_user:
            seed = int(kmeans_preferences.get("seed", cluster_defaults["kmeans"]["seed"]))
            k = 2 if upper == 2 else default_k
            with st.expander("Change how many groups you see"):
                st.caption("The current view shows products in groups based on their sales. Try another number if a group is too broad or too small. Changing this number does not change your sales data.")
                if upper > 2:
                    k = st.slider("Number of groups", 2, upper, default_k, key=f"cluster_k_{scope}")
                else:
                    st.caption("Two groups are available for this dataset.")
                cluster_confirmation_id = hashlib.sha256(str((k, seed)).encode()).hexdigest()[:12]
                confirm_cluster = st.checkbox("Remember this group count for next time", key=f"confirm_cluster_{scope}_{cluster_confirmation_id}")
                if st.button("Save my group count", disabled=not confirm_cluster, key=f"save_cluster_{scope}"):
                    save_user_model_preferences(owner, "kmeans", {"clusters": int(k), "seed": seed})
                    st.success("Your preferred group count is saved.")
                if kmeans_preferences:
                    confirm_reset = st.checkbox("Use the original group count again", key=f"confirm_cluster_reset_{scope}")
                    st.button("Reset group count", disabled=not confirm_reset, key=f"reset_cluster_{scope}",
                              on_click=_reset_clustering_preferences, args=(owner, scope))
        else:
            if upper > 2:
                k = st.slider("Number of clusters (k)", 2, upper, default_k, key=f"cluster_k_{scope}")
            else:
                k = 2
                st.caption("Only k = 2 is possible with three products.")
            seed = st.number_input("Random seed", 0, 999999, int(kmeans_preferences.get("seed", cluster_defaults["kmeans"]["seed"])), key=f"cluster_seed_{scope}")
        remember(f"kmeans_k_{scope}", k)
        params = {"n_clusters": k, "seed": int(seed)}
    else:
        left, right = st.columns(2)
        with left:
            eps_default = float(dbscan_preferences.get("eps", cluster_defaults["dbscan"]["eps"]))
            eps = st.slider("Neighborhood radius (epsilon)", 0.1, 5.0, min(max(recall(f"cluster_eps_{scope}", eps_default), 0.1), 5.0), 0.1, key=f"cluster_eps_{scope}",
                            help="Maximum distance between two products, in standardized units, to count as neighbors.")
        with right:
            min_samples_default = int(dbscan_preferences.get("min_samples", cluster_defaults["dbscan"]["min_samples"]))
            min_samples = st.slider("Minimum samples", 2, 8, min(max(recall(f"cluster_min_samples_{scope}", min_samples_default), 2), 8), key=f"cluster_min_samples_{scope}",
                                    help="Neighbors a product needs to form the core of a cluster.")
        params = {"eps": eps, "min_samples": min_samples}

try:
    members, profiles, scores = cluster_products(sales, algorithm, **params)
    log_activity(st.session_state.get("signed_in_user", "unknown"), "model_execution", algorithm.casefold(), {"products": n_products, "parameters": params})
except ValueError as error:
    st.warning(str(error))
    st.stop()

found = members.loc[members["cluster_id"].ne(-1), "cluster_id"].nunique()
with st.container(horizontal=True, gap="medium"):
    st.metric("Products grouped" if is_user else "Products analyzed", f"{len(members):,}", border=True, width=200)
    st.metric("Groups found" if is_user else "Clusters found", found, border=True, width=200)
    if algorithm == "DBSCAN":
        st.metric("Ungrouped products" if is_user else "Noise / outliers", int(members["cluster_id"].eq(-1).sum()), border=True, width=200)
if not is_user:
    if "silhouette" in scores:
        st.metric("Silhouette score", f"{scores['silhouette']:.3f}", border=True, width=200,
                  help="From −1 to 1. Higher means tighter, better-separated clusters.")
        st.metric("Davies–Bouldin index", f"{scores['davies_bouldin']:.3f}", border=True, width=200,
                  help="0 or more. Lower means better-separated clusters.")
    else:
        st.info("Validity scores need at least two clusters (excluding noise). Try other settings.")
if "days_since_sale" not in scores["features"]:
    st.caption("Recency was not used because the dataset has no sales dates.")
if not is_user:
    st.caption("Cluster numbers are algorithm outputs and do not rank products. "
               "Review the profiles below to name each group (for example, top sellers or slow movers).")

order = sorted(members["cluster"].unique(), key=lambda c: (c == NOISE_LABEL, c))
display_names = {group: ("Ungrouped" if group == NOISE_LABEL else f"Group {index + 1}")
                 for index, group in enumerate(order)} if is_user else {group: group for group in order}
if is_user:
    st.header("What your product groups show")
    st.caption("Groups describe similar sales patterns. Their numbers do not rank the products. Sales share is each group's portion of money earned in this dataset.")
    summaries = describe_product_groups(members, profiles)
    for group in order:
        summary = summaries[group]
        with st.container(border=True):
            st.subheader(f"{display_names[group]} · {summary['products']} products", anchor=False)
            st.write(summary["description"])
            st.caption("Examples: " + ", ".join(md_escape(name) for name in summary["examples"]))
            with st.container(horizontal=True, gap="medium"):
                st.metric("Share of sales", f"{summary['revenue_share']:.0%}",
                          help="The group's share of money earned from all products in this sales file.")
                st.metric("Average orders per product", f"{summary['avg_orders']:,.1f}",
                          help="About how many separate orders included each product in this group.")
                if pd.notna(summary["last_sale"]):
                    st.metric("Most recent sale", f"{summary['last_sale']:%d %b %Y}",
                              help="Latest recorded sale of any product in this group.")
            st.write("**Next step:** " + summary["next_step"])
            next_page = "basket.py" if summary["next_page"] == "basket" else "products.py"
            next_label = "Open Basket Analysis →" if summary["next_page"] == "basket" else "Open Product Analysis →"
            st.page_link(f"src/views/{next_page}", label=next_label)

colors = {c: (MUTED if c == NOISE_LABEL else CATEGORICAL[i % len(CATEGORICAL)]) for i, c in enumerate(order)}
members["bubble"] = members["orders"] + members["orders"].max() * 0.3  # keep small products visible
members["display_group"] = members["cluster"].map(display_names)
with st.expander("See the product map and detailed numbers") if is_user else st.container():
    st.header("Product group map" if is_user else "Cluster map")
    fig = px.scatter(members, x="units", y="revenue", color="display_group", size="bubble", size_max=28,
                     hover_name="product_name", category_orders={"display_group": [display_names[group] for group in order]},
                     color_discrete_map={display_names[group]: color for group, color in colors.items()},
                     labels={"units": "Units sold", "revenue": "Revenue (PHP)", "display_group": "", "orders": "Orders"})
    fig.update_traces(marker=dict(line=dict(color="white", width=1.5), opacity=0.9),
                      hovertemplate="<b>%{hovertext}</b><br>%{x:,.0f} units<br>₱%{y:,.2f}<extra></extra>")
    fig.update_layout(height=420, legend=dict(orientation="h", y=1.08, x=0))
    fig.update_yaxes(tickprefix="₱", tickformat=",.0f")
    chart(fig)
    st.caption("Bubble size shows how many orders include the product.")

    st.header("Detailed group numbers" if is_user else "Cluster profiles")
    st.dataframe(
        profiles.drop(columns="cluster_id").assign(cluster=lambda table: table["cluster"].map(display_names)).rename(columns={
            "cluster": "Group" if is_user else "Cluster", "products": "Products", "avg_units": "Avg. units", "avg_revenue": "Avg. revenue",
            "avg_orders": "Avg. orders", "avg_price": "Avg. price", "avg_days_since_sale": "Avg. days since sale"}),
        column_config={"Avg. units": COUNT, "Avg. revenue": st.column_config.ProgressColumn(
                           format="₱%,.0f", min_value=0, max_value=float(profiles["avg_revenue"].max())), "Avg. orders": st.column_config.NumberColumn(format="%.1f"),
                       "Avg. price": PESO, "Avg. days since sale": st.column_config.NumberColumn(format="%.1f")},
        hide_index=True, width="stretch",
    )

st.header("Products in each group" if is_user else "Member products")
chosen = st.selectbox("Choose a group" if is_user else "Cluster", order, key="cluster_selection", width=300,
                      format_func=display_names.get)
st.dataframe(
    members[members["cluster"].eq(chosen)][["product_name", "category", "units", "revenue", "orders"]].rename(columns={
        "product_name": "Product", "category": "Category", "units": "Units sold",
        "revenue": "Revenue (PHP)", "orders": "Orders"}),
    column_config={"Units sold": COUNT, "Revenue (PHP)": PESO},
    hide_index=True, width="stretch",
)

if not is_user and algorithm == "K-means" and upper > 2:
    with st.container():
        st.header("Choosing k")
        st.caption("Look for the k where inertia stops dropping sharply (the elbow). A higher silhouette score supports the same choice. The dashed line marks the k you selected.")
        elbow = elbow_table(sales, seed=int(params["seed"]))
        elbow_fig = make_subplots(specs=[[{"secondary_y": True}]])
        elbow_fig.add_trace(go.Scatter(x=elbow["k"], y=elbow["inertia"], name="Inertia", mode="lines+markers",
                                       line=dict(color=CATEGORICAL[0], width=2), marker=dict(size=8)))
        elbow_fig.add_trace(go.Scatter(x=elbow["k"], y=elbow["silhouette"], name="Silhouette", mode="lines+markers",
                                       line=dict(color=CATEGORICAL[1], width=2, dash="dot"), marker=dict(size=8)),
                            secondary_y=True)
        elbow_fig.add_vline(x=k, line=dict(color=MUTED, width=1, dash="dash"))
        elbow_fig.update_layout(height=320, legend=dict(orientation="h", y=1.12, x=0), hovermode="x unified")
        elbow_fig.update_xaxes(title="Number of clusters (k)", dtick=1)
        elbow_fig.update_yaxes(title="Inertia", secondary_y=False)
        elbow_fig.update_yaxes(title="Silhouette", secondary_y=True, showgrid=False)
        chart(elbow_fig)

with st.expander("How products are grouped" if is_user else "Features used"):
    st.write(", ".join(CLUSTER_FEATURES[f] for f in scores["features"])
             + (". These measures are adjusted to a common scale before grouping." if is_user
                else ". Features are standardized (z-scores) before clustering."))
