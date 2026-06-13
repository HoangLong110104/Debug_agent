import streamlit as st
from main import ingest_safe, debug_safe, delete_repo_data
from db import init_db

# =========================
# INIT
# =========================
init_db()

st.set_page_config(page_title="AI Debugger", layout="wide")

st.title("🧠 AI Debugger (RAG + Postgres)")
st.markdown("Debug lỗi từ **GitHub repo / local project**")

# =========================
# INPUT
# =========================

col1, col2 = st.columns(2)

with col1:
    repo = st.text_input(
        "📦 Repo (GitHub URL hoặc local path)",
        placeholder="https://github.com/... hoặc ./project"
    )

with col2:
    repo_name = st.text_input(
        "🏷 Repo Name (để lưu DB)",
        placeholder="my_repo"
    )

st.markdown("### ⚠️ Error Input")

error = st.text_area(
    "Paste error (log / html / json / text)",
    height=250,
    placeholder="""Ví dụ:
TypeError: unsupported operand
File "auth/login.py", line 45
"""
)

# =========================
# ACTION BUTTONS
# =========================

col1, col2, col3 = st.columns(3)

# INGEST
with col1:
    if st.button("📥 Ingest Repo"):
        if repo and repo_name:
            with st.spinner("Đang ingest repo..."):
                ingest_error = ingest_safe(repo_name, repo)
            if ingest_error:
                st.error(f"❌ Ingest lỗi: {ingest_error}")
            else:
                st.success("✅ Ingest xong!")
        else:
            st.warning("❗ Nhập repo + repo_name")

# DEBUG
with col2:
    if st.button("🚀 Debug"):
        if repo_name and error:
            with st.spinner("Đang phân tích lỗi..."):
                result, debug_error = debug_safe(repo_name, error)

            if debug_error:
                st.error(f"❌ Debug lỗi: {debug_error}")
            else:
                result, candidates = result
                st.success("✅ Debug xong!")

                # RESULT
                st.markdown("## 🎯 Result")
                st.code(result, language="json")

                # CANDIDATES
                st.markdown("## 🧠 Candidate Functions")

                for c in candidates:
                    with st.expander(f"{c['file']} :: {c['function']}"):
                        st.code(c["code"], language="python")

        else:
            st.warning("❗ Nhập repo_name + error")

# DELETE
with col3:
    confirm = st.checkbox("✅ Xác nhận xoá repo data")

    if st.button("🗑 Delete Repo Data"):
        if not repo_name:
            st.warning("❗ Nhập repo_name")
        elif not confirm:
            st.warning("⚠️ Tick xác nhận trước khi xoá")
        else:
            with st.spinner("Đang xoá dữ liệu..."):
                delete_repo_data(repo_name)

            st.success(f"✅ Đã xoá data repo: {repo_name}")

# =========================
# DEBUG PANEL
# =========================

st.markdown("---")
st.markdown("## 🛠 Debug Panel")

show_debug = st.checkbox("Show debug info")

if show_debug:
    st.info("""
    - Ingest: parse code → lưu PostgreSQL
    - Debug: parse error → retrieve → LLM
    - Delete: xoá toàn bộ data repo khỏi DB
    """)

# =========================
# FOOTER
# =========================

st.markdown("---")
st.caption("🚀 AI Debugger - RAG System (PostgreSQL + GPT-5-mini)")