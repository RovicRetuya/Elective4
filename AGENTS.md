# BAISKET – notes for contributors and coding agents

## Commands (repository root)
- Create the environment with Python 3.12+: `py -3.12 -m venv .venv` (Windows) or `python3 -m venv .venv`.
- Install: `pip install -r requirements-dev.txt` (includes runtime dependencies).
- Run: `streamlit run app.py`. `.streamlit/config.toml` binds to localhost and disables usage telemetry.
- Test: `python -m pytest -q`. No separate build, lint, or typecheck step is configured.

## Layout and rules
- `src/analytics.py` holds all calculations as pure functions (DataFrame in, new objects out). Keep Streamlit calls out of it so it stays unit-testable.
- `src/views/*.py` only render; they call analytics and `src/ui.py` helpers.
- `app.py` owns `st.navigation`. In AppTest, start from `app.py`, run once, then `switch_page("src/views/<page>.py").run()`.
- The active dataset lives in `st.session_state["active_sales"]` via `src/state.py`. Widget state is cleared when a page is left, so use `state.remember/recall` for settings shared between screens (for example, the K-means k used by Recommendations).
- Count orders with distinct transaction IDs, never line counts.
- Missing dates stay `NaT`; date-based screens drop those rows through `ui.period_and_category_filter`. Never fill dates with a placeholder.
- Slow-mover recency is measured at the end of the selected period, not today.
- Escape user-supplied text such as file names: `html.escape` inside `st.html`, `ui.md_escape` inside Markdown.
- Keep money metrics in `st.container(horizontal=True)` rows; fixed-width columns clip currency values.
- Rule-table percentages are already scaled to percentage points; format with `%.2f%%`.
- Do not commit proposal documents or real merchant data.
- Styling lives in `src/theme.py` (CSS and the Plotly template) and `.streamlit/config.toml` (theme colors and fonts). Render charts through `ui.chart()`; Streamlit replaces Plotly's default template, so the helper applies ours explicitly.
- Streamlit's run-on-save does not reload imported modules such as `src/theme.py` or `src/ui.py`; restart the server after editing them.
- Use `ui.page_header()` for every screen so the title, woven ribbon, and description stay consistent.
