# BAISKET

**An Intelligent Product Bundling and Cross-Selling Decision Support System for Small Online Businesses Using Market Basket Analysis**

BAISKET is a Streamlit web application that helps small online shops review their sales, group products by sales behavior, and find products that customers buy together. It runs locally on a built-in sample dataset or on a sales CSV that you upload.

Capstone project, BS Information Technology (Data Analytics), Pangasinan State University – Urdaneta City Campus.

## Features

| Screen | What it does |
|---|---|
| **Sales Overview** | Revenue, distinct orders, average order value, units sold; daily revenue trend, revenue by category, monthly revenue, peak day. Filter by period and category. |
| **Product Analysis** | Product rankings by revenue or units, product details, and slow movers (≤ 5 units in the period, or ≥ 30 days since the last sale). |
| **Clustering** | K-means (adjustable k) or DBSCAN (adjustable epsilon and minimum samples) on standardized product features; cluster map, profiles, members, silhouette score, Davies–Bouldin index, and an elbow chart for choosing k. |
| **Recommendations** | Apriori association rules on all orders or within a K-means product cluster; adjustable minimum support, confidence, and lift; bundle and cross-sell suggestions. |
| **Reports** | Export sales performance, product performance, clustering, market basket, bundle, cross-sell, data-quality, and inventory reports as CSV, Excel workbooks, or PDF. Reports use the active workspace dataset; data-quality exports use a selected saved version. |
| **Data Upload** | CSV preview, automatic column detection with manual mapping, validation and cleaning summary, cleaned CSV download, and activation for all screens. |
| **Businesses** | Create shared business workspaces, invite existing User accounts, choose view/upload/modify/member-management permissions, delete a business after owner confirmation with a 30-day recovery window, or request Admin approval to transfer ownership. Owners can request recovery from Account Settings; Admin approves or rejects the request. |
| **Guide** | View Admin-published sales and inventory CSV examples, download them, and read plain-language explanations of uploads and analytics. |
| **Profile customization** | Change your account display name and picture; business owners can change a business name and picture. |
| **Admin business monitoring** | Inspect business owners, status, creation and deletion times, recovery deadlines, members, permissions, join times, and review ownership-transfer and recovery requests. Expired deleted businesses are automatically purged the next time the application accesses its database. |

## Getting started

Requires **Python 3.12 or later**.

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

macOS / Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/streamlit run app.py
```

Open <http://127.0.0.1:8501>. Stop the server with Ctrl+C.

## Design

The interface uses a compact deep-green navigation rail, a soft neutral workspace, turmeric highlights, grouped metric cards, and clear data tables. Charts share one Plotly template defined in `src/theme.py`; layouts reflow from desktop down to phone width.

## Uploading your own data

Upload a CSV with **one row per product in an order**.

| Field | Required | Notes |
|---|---|---|
| Transaction / order ID | Yes | Rows with the same ID form one basket |
| Product name | Yes | |
| Quantity | Yes | Must be greater than 0 |
| Unit price | Yes | Must be greater than 0; `₱`, `$`, `PHP` and commas are removed |
| Product ID / SKU | No | Defaults to the lower-cased product name |
| Category | No | Defaults to `Uncategorized` |
| Sales date | No | Rows without a valid date are kept for clustering and rules, but excluded from period-based screens |

Common header names (for example `order_id`, `invoice`, `qty`, `price`, `order date`) are detected automatically. Exact duplicate lines are removed, and the cleaning summary shows how many rows were removed and why.

Do not upload customer names, contact details, or other personal information. Uploaded business data is stored in the local protected `data/private` directory and isolated by business. Members can only access the workspace and actions granted to their account. Keep this directory private and do not commit it.

## How the analytics work

- **Revenue** = quantity × unit price. **Orders** = distinct transaction IDs.
- **Clustering features** (per product): units sold, revenue, number of orders, average selling price, and days since the last sale. Features are standardized (z-scores) before fitting. Cluster numbers are algorithm outputs and do not rank products; name the groups after reviewing their profiles.
- **Association rules** use mlxtend's Apriori. Each product counts once per order. Only rules with lift > 1 are shown. Rules with two products are labeled *cross-sell*; rules with three or more are labeled *bundle*. In cluster scope, baskets keep only that cluster's products, and support is relative to orders containing at least one of them.

## Project structure

```
app.py                  Entry point: page setup and navigation
src/analytics.py        Data cleaning, metrics, clustering, and association rules (no Streamlit code)
src/sample_data.py      Deterministic built-in sample (8 products, 120 orders, Jul–Sep 2026)
src/state.py            Active dataset shared across screens
src/theme.py            Colors, fonts, chart template, and page CSS
src/ui.py               Shared filters, page header, and chart helpers
src/views/              One script per screen
tests/                  pytest unit tests and Streamlit AppTest screen tests
docs/archive/           Notes from the earlier clickable prototype
```

## Tests

```bash
python -m pytest -q
```

## Limitations

- Works on uploaded CSV files; there is no live store connection or online commerce integration. Accounts and business workspaces use a local SQLite database.
- Results depend on data size and quality. Small datasets give less reliable clusters, and rules need enough orders with more than one product.
- Rules show which products are bought together, not why, and do not guarantee higher sales.
- Sales analysis only; no inventory or stock management.
