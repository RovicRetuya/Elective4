"""Screenshot-inspired green-and-gold application theme."""
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

INDIGO = "#207553"
INDIGO_DEEP = "#123D2F"
TURMERIC = "#F5AE35"
PANDAN = "#207553"
ROSE = "#BD806C"
INK = "#112D29"
MUTED = "#52675F"
GRID = "#E7EEEA"
PAPER = "#F5F8F5"
CATEGORICAL = [INDIGO, TURMERIC, "#6582D8", ROSE, "#A47EB4", "#58A5A0", "#B08A5A", "#8A93B8"]
BODY_FONT = "Inter, Arial, sans-serif"
HEADING_FONT = BODY_FONT
pio.templates["baisket"] = go.layout.Template(layout=dict(
    font=dict(family=BODY_FONT, color=INK, size=13), colorway=CATEGORICAL,
    paper_bgcolor="white", plot_bgcolor="white",
    xaxis=dict(gridcolor=GRID, zeroline=False, showgrid=False, tickfont=dict(color=MUTED, size=11)),
    yaxis=dict(gridcolor=GRID, zeroline=False, griddash="dash", tickfont=dict(color=MUTED, size=11)),
    hoverlabel=dict(bgcolor="white", bordercolor=INDIGO, font=dict(color=INK)),
    margin=dict(l=5, r=15, t=15, b=5), legend=dict(orientation="h"),
))
TEMPLATE = "plotly_white+baisket"

CSS = """
<style>
:root { --green:#123d2f; --gold:#ffbd43; --ink:#112d29; --muted:#52675f; --line:#dce6e0; }
[data-testid="stHeader"] {display:none;}
[data-testid="stMainBlockContainer"] {max-width:2600px; padding:0 52px 64px;}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {gap:28px;}
[data-testid="stMain"] h1 {font-size:26px; font-weight:650; letter-spacing:-.8px; padding:0; line-height:1.35;}
[data-testid="stMain"] h2 {font-size:18px; font-weight:600; letter-spacing:-.3px; padding:0 0 4px;}
[data-testid="stMain"] h3 {font-size:18px; font-weight:600; padding:0 0 6px;}
[data-testid="stCaptionContainer"] p {font-size:14px; line-height:1.6; color:var(--muted);}
[data-testid="stMarkdownContainer"] p {line-height:1.6;}
.st-key-topbar {background:var(--green); padding:16px 0; width:100% !important; box-shadow:0 0 0 100vmax var(--green); clip-path:inset(0 -100vmax);}
.st-key-topbar [data-testid="stHorizontalBlock"] {flex-wrap:nowrap;}
.st-key-navlinks {justify-content:center; gap:4px !important;}
.st-key-navlinks a {padding:14px 12px; border-radius:10px; font-size:14px; white-space:nowrap;}
.st-key-navlinks a p {font-size:14px; font-weight:650;}
.st-key-topbar .st-key-navlinks a,.st-key-topbar .st-key-navlinks a * {color:#ffffff !important; -webkit-text-fill-color:#ffffff !important; opacity:1 !important;}
.st-key-topbar .st-key-navlinks [class*="st-key-nav_active"] a,.st-key-topbar .st-key-navlinks [class*="st-key-nav_active"] a * {color:#123d2f !important; -webkit-text-fill-color:#123d2f !important;}
.st-key-topbar,.st-key-page_header {max-width:none !important;}
.bk-logo {position:relative;width:35px;height:33px;border:2px solid #ffbd43;border-top-color:transparent;border-radius:7px;display:flex;align-items:flex-end;justify-content:center;gap:4px;padding:7px 5px;transform:rotate(4deg);flex-shrink:0;}
.bk-logo::before {content:"";position:absolute;top:-8px;left:7px;width:18px;height:12px;border:2px solid #ffbd43;border-bottom:0;border-radius:15px 15px 0 0;}
.bk-logo i {width:4px;height:9px;background:#ffbd43;border-radius:3px;}
.bk-logo i:nth-child(2) {height:15px;}
.bk-logo i:nth-child(3) {height:12px;}
[data-testid="stLayoutWrapper"]:has(> .st-key-topbar) {position:sticky;top:0;z-index:100;}
.st-key-topbar [class*="st-key-nav_active"] [data-testid="stPageLink-NavLink"] {background:var(--gold); color:#123d2f !important;}
.st-key-topbar [data-testid="stPageLink-NavLink"]:hover {background:#275641;}
.st-key-topbar [class*="st-key-nav_active"] [data-testid="stPageLink-NavLink"]:hover {background:var(--gold) !important;}
.bk-brand {display:flex; align-items:center; gap:10px; color:white;}
.bk-brand svg {width:40px;height:44px;flex-shrink:0;}
.bk-word {font-size:25px;font-weight:750;letter-spacing:1px;line-height:1.2;}
.bk-word span {color:var(--gold);}
.bk-tag {font-size:9px;color:#c2d5cb;margin-top:6px;line-height:1.4;max-width:235px;}
.bk-dataset {border:1px solid #406051;border-radius:11px;padding:10px 12px;display:flex;align-items:center;gap:10px;color:white;background:#1c4938;min-height:52px;}
.bk-dataset small {font-size:9px;letter-spacing:1px;color:#bfd2c7;display:block;}
.bk-dataset b {font-size:12px;font-weight:600;display:block;overflow-wrap:anywhere;}
.bk-dot {width:8px;height:8px;flex-shrink:0;border-radius:50%;background:#66d5a3;box-shadow:0 0 0 4px #66d5a317;}
.st-key-page_header {background:white; padding:24px 0; border-bottom:1px solid var(--line); margin-top:-24px; width:100% !important; box-shadow:0 0 0 100vmax white; clip-path:inset(0 -100vmax);}
.st-key-page_header > [data-testid="stHorizontalBlock"] {max-width:2500px;margin:auto;}
.bk-lede {color:var(--muted);font-size:14px;margin:5px 0 0;}
.bk-profile {display:flex;align-items:center;justify-content:flex-end;gap:12px;min-height:60px;}
.bk-avatar {width:38px;height:38px;border-radius:50%;background:#dfefe7;display:grid;place-items:center;font-size:12px;color:#165b42;font-weight:700;}
.bk-profile strong {display:block;font-size:13px;}
.bk-profile small {font-size:12px;color:var(--muted);}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:15px;}
div[class*="st-key-panel_"] {background:white;border:1px solid var(--line);border-radius:16px;padding:26px;box-shadow:0 5px 18px #123d2f08;}
[data-testid="stMetric"] {background:white;border:1px solid var(--line);border-radius:15px;padding:24px !important;min-height:132px;box-shadow:0 4px 14px #123d2f08;}
[data-testid="stMetricLabel"] p {color:var(--muted);font-size:13px;}
[data-testid="stMetricValue"] {font-size:27px;font-weight:650;letter-spacing:-.6px;}
[data-testid="stMetricDelta"] {font-size:12px;}
[data-testid="stDataFrame"] {border-radius:8px;}
[data-testid="stButton"] button, [data-testid="stDownloadButton"] button {min-height:42px;font-size:13px;}
button:focus-visible, a:focus-visible, input:focus-visible, summary:focus-visible {outline:3px solid #d89925 !important;outline-offset:3px;}
[data-testid="stExpander"] {border-color:var(--line);background:#ffffff80;border-radius:10px;}
[data-testid="stExpander"] summary p {font-size:13px;}
.bk-category {margin-top:22px;}
.bk-category-label {display:flex;justify-content:space-between;font-size:12px;margin-bottom:9px;gap:12px;}
.bk-track {height:8px;border-radius:10px;background:#eef3f0;overflow:hidden;}
.bk-track span {display:block;height:100%;border-radius:10px;}
.bk-note {background:#edf7f1;border:1px solid #d5e9dd;border-radius:14px;padding:20px 24px;display:flex;gap:18px;align-items:center;}
.bk-note-icon {background:white;border-radius:12px;width:46px;height:46px;display:grid;place-items:center;color:#207553;font-size:25px;flex-shrink:0;}
.bk-note strong {font-size:16px;display:block;margin-bottom:5px;}
.bk-note p {font-size:13px;color:#526d60;margin:0;line-height:1.65;}
.bk-focus {background:linear-gradient(105deg,#123d2f,#216e50);color:white;border-radius:15px;padding:28px;display:flex;justify-content:space-between;align-items:center;gap:20px;}
.bk-focus small {color:#ffcc65;letter-spacing:1.4px;font-size:10px;font-weight:700;}
.bk-focus h2 {color:white !important;font-size:22px !important;margin:10px 0 5px;}
.bk-focus p {font-size:13px;color:#d5e9df;margin:0;line-height:1.6;}
.bk-focus-count {border:1px solid #ffffff30;border-radius:12px;background:#ffffff10;padding:15px 24px;text-align:center;flex-shrink:0;}
.bk-focus-count b {font-size:27px;display:block;}
.bk-focus-count span {font-size:11px;}
div[class*="st-key-panel_recommendation"] {border-top:3px solid #207553;}
.bk-reco-card {background:#ffffff;border:1px solid #d7e5dd;border-top:4px solid #207553;border-radius:12px;padding:18px 20px;min-height:195px;box-shadow:0 3px 10px #123d2f0b;}
.bk-reco-label {color:#207553;font-size:10px;font-weight:750;letter-spacing:1.5px;margin-bottom:9px;}
.bk-reco-card h3 {color:#123d2f;font-size:16px;line-height:1.35;margin:0 0 14px;}
.bk-reco-card h3 span {color:#c18a24;font-weight:500;padding:0 3px;}
.bk-reco-card p {color:#52675c;font-size:13px;line-height:1.5;margin:8px 0;}
.bk-reco-card .bk-reco-evidence {color:#123d2f;font-size:14px;margin-bottom:12px;}
.bk-reco-card details {border-top:1px solid #e4eee8;margin-top:14px;padding-top:11px;color:#52675c;}
.bk-reco-card summary {color:#176449;font-size:12px;font-weight:650;cursor:pointer;}
.bk-reco-card details p {font-size:12px;margin-bottom:0;}
.bk-eyebrow {color:#426c59;letter-spacing:1.5px;font-size:10px;font-weight:600;margin-bottom:12px;}
.bk-evidence {background:#f5f8f6;border-radius:9px;padding:14px;font-size:13px;color:#52675c;line-height:1.6;}
.bk-slow {border:1px solid #efcf92;background:#fffaf1;border-radius:14px;padding:22px;display:flex;gap:25px;align-items:center;justify-content:space-between;}
.bk-slow strong {display:block;font-size:18px;margin:5px 0;}
.bk-slow p {font-size:13px;color:#746c58;margin:0;}
.bk-detail-grid {display:grid;grid-template-columns:1fr 1fr;margin:18px 0;}
.bk-detail-grid div {border:1px solid var(--line);padding:15px;}
.bk-detail-grid small {display:block;font-size:11px;color:var(--muted);margin-bottom:8px;}
.bk-detail-grid b {font-size:17px;overflow-wrap:anywhere;}
.bk-detail-grid {min-width:0;}
.bk-detail-grid div {min-width:0;}
.bk-upload-intro {text-align:center;padding:12px 0;}
.bk-upload-icon {margin:0 auto 20px;background:#e9f3ed;color:#176449;border-radius:16px;font-size:32px;width:64px;height:64px;display:grid;place-items:center;}
.bk-upload-intro h2 {font-size:23px !important;}
.bk-upload-intro p {font-size:13px;color:var(--muted);}
.st-key-panel_upload {max-width:740px;margin:12px auto;}
.st-key-panel_upload [data-testid="stFileUploaderDropzone"] {background:#f7fbf8;border:1px dashed #7db49b;min-height:170px;border-radius:12px;}
.bk-steps {display:flex;align-items:center;justify-content:center;gap:25px;font-size:12px;color:#74857b;margin:8px 0 20px;}
.bk-steps b {color:#176449;}
.bk-steps i {height:1px;width:90px;background:#dce6df;}
.bk-pair-grid {display:grid;grid-template-columns:repeat(3,1fr);gap:14px;}
.bk-pair {border:1px solid var(--line);border-radius:12px;padding:18px;}
.bk-pair strong {font-size:13px;}
.bk-pair p {font-size:12px;color:var(--muted);}
.st-key-login_shell {max-width:430px;margin:8vh auto 0;background:white;border:1px solid var(--line);border-radius:18px;padding:36px;box-shadow:0 12px 35px #123d2f12;}
.bk-login-brand {display:flex;align-items:center;gap:12px;margin-bottom:30px;}
.bk-login-brand .bk-word {color:var(--ink);}
.st-key-login_shell h1 {font-size:28px !important;margin-bottom:4px;}
.st-key-login_shell [data-testid="stForm"] {border:0;padding:0;margin-top:22px;}
.st-key-login_shell [data-testid="stExpander"] {margin-top:22px;}
/* Product details need useful width; stack below the table on smaller laptops. */
@media (max-width:1100px) {
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-panel_product_detail) {flex-direction:column;}
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-panel_product_detail) > [data-testid="stColumn"] {width:100%;flex:1 1 100%;}
}
@media (max-width:800px) {
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [class*="st-key-panel_"]) {flex-direction:column;}
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [class*="st-key-panel_"]) > [data-testid="stColumn"] {width:100%;flex:1 1 100%;}
  [data-testid="stMetricValue"] {overflow-wrap:anywhere;white-space:normal;}
  .bk-category-label {flex-wrap:wrap;}
}
@media (max-width:1200px) {
  .st-key-topbar > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {display:grid;grid-template-columns:1.4fr 1fr;gap:16px;}
  .st-key-topbar > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {width:100%;min-width:0;}
  .st-key-topbar > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) {grid-column:1 / -1;grid-row:2;}
  .st-key-navlinks {justify-content:flex-start;overflow-x:auto;max-width:calc(100vw - 60px) !important;}
}
@media (max-width:640px) {
  [data-testid="stMain"] {overflow-x:hidden;}
  [data-testid="stMainBlockContainer"] {padding:0 16px 30px;}
  .st-key-topbar,.st-key-page_header {padding:16px 0;}
  .st-key-navlinks {max-width:calc(100vw - 32px) !important;}
  .st-key-page_header [data-testid="stColumn"]:last-child {display:none;}
  .bk-profile {display:none;}
  .st-key-page_header [data-testid="stColumn"]:first-child {flex:1 1 100%;}
  .bk-word {font-size:21px;}
  .bk-tag {font-size:8px;}
  .bk-note {align-items:flex-start;padding:16px;}
  .bk-focus {padding:22px;}
  .bk-focus-count {display:none;}
  .bk-slow {align-items:flex-start;flex-direction:column;}
  .bk-pair-grid {grid-template-columns:1fr;}
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stElementContainer"] [data-testid="stMetric"]) {display:grid;grid-template-columns:1fr 1fr;}
  [data-testid="stMetric"] {min-height:120px;padding:15px !important;}
  [data-testid="stMetricValue"] {font-size:22px;}
  .bk-steps {gap:10px;}
  .bk-steps i {width:20px;}
}
</style>
"""

def apply_style():
    st.html(CSS)

