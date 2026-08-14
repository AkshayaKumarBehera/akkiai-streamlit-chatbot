# assets/

Static files the UI references but that aren't Python — nothing here is
imported by name, only loaded by path.

- Images: an app icon/logo passed to `st.set_page_config(page_icon=...)` or
  `st.image(...)` in `ui/sidebar.py`.
- `custom.css`: a stylesheet injected in `app.py` via
  `st.markdown(f"<style>{open('assets/custom.css').read()}</style>", unsafe_allow_html=True)`
  for tweaks Streamlit's theming config (`.streamlit/config.toml`) can't reach.
- Any other static file (favicon, sample avatars) the UI layer serves as-is.

Nothing here should contain logic — that belongs in `ui/` or `utils/`.
