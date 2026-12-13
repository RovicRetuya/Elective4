"""Small rendering helpers shared by the screens."""
import html
import re
from typing import NamedTuple

import pandas as pd
import streamlit as st

from src.analytics import ALL_CATEGORIES, dated_sales, filter_sales
from src.repository import account_profile
from src.theme import TEMPLATE
from src.state import current_role, display_name, recall, remember, signed_in_user

PLOTLY_CONFIG = {"displaylogo": False}
PESO = st.column_config.NumberColumn(format="₱%,.2f")
COUNT = st.column_config.NumberColumn(format="%,.0f")
DATE = st.column_config.DateColumn(format="DD MMM YYYY")


def md_escape(text: str) -> str:
    """Escape Markdown so user-supplied names (such as file names) render as plain text."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$])", r"\\\1", str(text))


def peso(value: float) -> str:
    return f"₱{value:,.2f}"


def page_header(title: str, lede: str) -> None:
    """White full-width title strip matching the reference layout."""
    with st.container(key="page_header"):
        title_area, profile = st.columns([5, 1], vertical_alignment="center")
        with title_area:
            st.title(title, anchor=False)
            st.html(f'<p class="bk-lede">{html.escape(lede)}</p>')
        with profile:
            role = current_role()
            profile_name = display_name()
            picture_path = account_profile(signed_in_user()).get("picture_path") if signed_in_user() else ""
            avatar, profile_text = st.columns([1, 3], vertical_alignment="center")
            with avatar:
                if picture_path:
                    st.image(picture_path, width=44)
                else:
                    st.html(f'<span class="bk-avatar">{html.escape(role[:2].upper())}</span>')
            with profile_text:
                st.html(f'<div class="bk-profile"><div><strong>{html.escape(profile_name)}</strong><small>{html.escape(role)} workspace</small></div></div>')
            st.page_link("src/views/settings.py", label="Account settings", icon=":material/settings:")
    if notice := st.session_state.pop("action_complete_notice", None):
        st.success(notice)


def finish_action(message: str) -> None:
    """Keep a completion message visible after a state-changing rerun."""
    st.session_state["action_complete_notice"] = message


def confirmation_key(action: str) -> str:
    """Give each completed confirmation a fresh checkbox key after rerun."""
    nonce_key = f"_confirmation_nonce_{action}"
    return f"confirm_{action}_{st.session_state.get(nonce_key, 0)}"


def reset_confirmation(action: str) -> None:
    nonce_key = f"_confirmation_nonce_{action}"
    st.session_state[nonce_key] = int(st.session_state.get(nonce_key, 0)) + 1


def brand():
    st.html('''<div class="bk-brand"><span class="bk-logo" aria-hidden="true"><i></i><i></i><i></i></span><div><div class="bk-word">BAIS<span>KET</span></div><div class="bk-tag">See what sells, what stalls, and what customers buy together.</div></div></div>''')


def explainer(title, text, icon="↗"):
    st.html(f'<div class="bk-note"><div class="bk-note-icon" aria-hidden="true">{html.escape(icon)}</div><div><strong>{html.escape(title)}</strong><p>{html.escape(text)}</p></div></div>')


def chart(fig, **kwargs) -> None:
    """Render a Plotly figure with the BAISKET template instead of Streamlit's theme."""
    # Streamlit swaps in its own default template, so apply ours and the panel colors explicitly.
    fig.update_layout(template=TEMPLATE, plot_bgcolor="white", paper_bgcolor="white")
    st.plotly_chart(fig, width="stretch", theme=None, config=PLOTLY_CONFIG, **kwargs)


class Selection(NamedTuple):
    sales: pd.DataFrame      # rows in the period and category
    start: pd.Timestamp
    end: pd.Timestamp
    category: str
    dated: pd.DataFrame      # all rows with a date (for comparisons)


def period_and_category_filter(sales: pd.DataFrame, key: str) -> Selection | None:
    """Render the period and category filters; return None when the screen should stop."""
    dated = dated_sales(sales)
    undated = len(sales) - len(dated)
    if dated.empty:
        st.info("This dataset has no sales dates, so period-based views are unavailable. "
                "Basket Analysis and Recommendations still work.")
        return None

    first, last = dated["sales_date"].min().date(), dated["sales_date"].max().date()
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
        saved_period = recall(f"{key}_dates", (first, last))
        if any(day < first or day > last for day in saved_period):
            saved_period = (first, last)
        period = st.date_input("Sales period", value=saved_period, min_value=first, max_value=last,
                               key=f"{key}_dates", format="DD/MM/YYYY", width=300)
        categories = [ALL_CATEGORIES, *sorted(dated["category"].astype(str).unique())]
        saved_category = recall(f"{key}_category", ALL_CATEGORIES)
        category = st.selectbox("Product category", categories, index=categories.index(saved_category) if saved_category in categories else 0,
                                key=f"{key}_category", width=260)
    remember(f"{key}_dates", period)
    remember(f"{key}_category", category)
    if undated:
        st.caption(f"{undated:,} row(s) without a sales date are left out of this screen.")
    if not isinstance(period, (tuple, list)) or len(period) != 2:
        st.info("Choose an end date to complete the sales period.")
        return None
    start, end = pd.Timestamp(period[0]), pd.Timestamp(period[1])
    return Selection(filter_sales(dated, period[0], period[1], category), start, end, category, dated)
