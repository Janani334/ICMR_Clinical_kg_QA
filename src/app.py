import base64
import html
import re
import time
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="ICMR Clinical Guideline Assistant",
    page_icon=":material/stethoscope:",
    layout="wide",
)


# ---------------------------------------------------------------- background
def background_css():
    """Use src/assets/background.jpg|png if present (your own photo), else the built-in SVG."""
    assets = Path(__file__).parent / "assets"
    for name, mime in [("background.jpg", "image/jpeg"), ("background.jpeg", "image/jpeg"),
                       ("background.png", "image/png"), ("medical_bg.svg", "image/svg+xml")]:
        path = assets / name
        if path.exists():
            data = base64.b64encode(path.read_bytes()).decode()
            image = f'url("data:{mime};base64,{data}")'
            if mime == "image/svg+xml":
                return image
            # real photo: add a soft white veil so text stays readable
            return f"linear-gradient(rgba(255,255,255,.35), rgba(255,255,255,.35)), {image}"
    return "linear-gradient(135deg, #DCF1EE 0%, #F2F9FC 50%, #D6EAF5 100%)"


BG = background_css()

# Optional moving background: put an MP4 at src/static/background.mp4
# (needs  [server] enableStaticServing = true  in .streamlit/config.toml)
HAS_VIDEO = (Path(__file__).parent / "static" / "background.mp4").exists()
if HAS_VIDEO:
    BG = "#FFFFFF"   # white under the video acts as a soft veil
VIDEO_CSS = """
#bgvid {
    position: fixed; inset: 0; width: 100vw; height: 100vh;
    object-fit: cover; z-index: -1; opacity: .72; pointer-events: none;
}
[data-testid="stAppViewContainer"] { position: relative; z-index: 0; background: transparent; }
[data-testid="stMain"], [data-testid="stMainBlockContainer"] { background: transparent; }
""" if HAS_VIDEO else ""

# ---------------------------------------------------------------- styles (glass look)
st.markdown(
    f"""
<style>
.stApp {{
    background: {BG} center / cover no-repeat fixed;
}}
[data-testid="stHeader"] {{ background: transparent; }}
{VIDEO_CSS}
.block-container {{ padding-top: 2rem; max-width: 1050px; }}

/* sidebar: frosted glass */
[data-testid="stSidebar"] {{ background: transparent; border-right: 1px solid rgba(255,255,255,.7); }}
[data-testid="stSidebar"] > div:first-child {{
    background: rgba(255,255,255,.42);
    backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
}}

/* glass panels: form, bordered containers, expanders, status box */
[data-testid="stForm"],
[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stExpander"] details {{
    background: rgba(255,255,255,.72) !important;
    backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
    border: 1px solid rgba(255,255,255,.75) !important;
    border-radius: 14px !important;
    box-shadow: 0 8px 30px rgba(15,118,110,.08);
}}

/* quick-query buttons: glass chips */
.stButton > button {{
    background: rgba(255,255,255,.6);
    backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
    border: 1px solid rgba(15,118,110,.22);
    color: #134E4A; border-radius: 10px;
}}
.stButton > button:hover {{ background: rgba(255,255,255,.9); border-color: #0F766E; color: #0F766E; }}

/* header card */
.hero {{
    background: rgba(255,255,255,.45);
    backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
    border: 1px solid rgba(255,255,255,.8);
    box-shadow: 0 10px 40px rgba(15,118,110,.10);
    border-radius: 18px; padding: 28px 32px; margin-bottom: 1.4rem;
    display: flex; justify-content: space-between; align-items: flex-end; gap: 24px; flex-wrap: wrap;
}}
.hero .eyebrow {{ font-size: .78rem; letter-spacing: .12em; text-transform: uppercase;
                 color: #0F766E; font-weight: 700; }}
.hero h1 {{ color: #134E4A; font-size: 2.1rem; margin: .3rem 0 .4rem 0; padding: 0; }}
.hero p {{ margin: 0; color: #37474F; max-width: 620px; font-size: .95rem; line-height: 1.55; }}
.badges {{ display: flex; gap: 8px; flex-wrap: wrap; }}
.badge {{ background: rgba(15,118,110,.10); color: #0F766E; border: 1px solid rgba(15,118,110,.25);
          padding: 6px 12px; border-radius: 999px; font-size: .8rem; font-weight: 700; white-space: nowrap; }}

.section-label {{ font-size: .74rem; letter-spacing: .1em; text-transform: uppercase;
                  color: #37474F; font-weight: 700; margin: .9rem 0 .45rem 0; }}

.guide-card {{
    border-left: 5px solid #0F766E; background: rgba(255,255,255,.6);
    backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
    border-radius: 14px; padding: 16px 20px; margin: 1rem 0 .6rem 0;
    box-shadow: 0 8px 30px rgba(15,118,110,.08);
}}
.guide-card .label {{ font-size: .72rem; letter-spacing: .1em; text-transform: uppercase;
                      color: #0F766E; font-weight: 700; }}
.guide-card .title {{ font-size: 1.3rem; font-weight: 700; color: #1F2933; margin: .2rem 0; }}
.guide-card .meta {{ font-size: .85rem; color: #37474F; }}

.chips {{ display: flex; gap: 8px; flex-wrap: wrap; margin: .2rem 0 .9rem 0; }}
.chip {{ background: rgba(255,255,255,.6); color: #115E59; border: 1px solid rgba(15,118,110,.25);
         padding: 4px 10px; border-radius: 6px; font-size: .8rem; font-weight: 600; }}

.source-row {{
    background: rgba(255,255,255,.6); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
    border: 1px solid rgba(255,255,255,.8); border-radius: 12px; padding: 12px 16px; margin-bottom: 8px;
}}
.source-row .num {{ display: inline-block; min-width: 34px; font-weight: 700; color: #0F766E; }}
.source-row .name {{ font-weight: 600; color: #1F2933; }}
.source-row .file {{ color: #37474F; font-size: .82rem; margin-left: 34px; }}

/* ---------- strong, dark, bold text for readability over the photo ---------- */
.stApp, .stApp p, .stApp li, .stApp label, .stApp span, .stApp div {{ color: #0F1C1A; }}
.stMarkdown p, .stMarkdown li {{ font-weight: 500; }}
.stMarkdown strong {{ font-weight: 800; color: #062925; }}
h1, h2, h3, h4 {{ color: #062925 !important; font-weight: 800 !important; }}

.hero h1 {{ color: #062925 !important; font-weight: 800 !important; }}
.hero p {{ color: #142624 !important; font-weight: 600; }}
.hero .eyebrow {{ color: #0B5D55 !important; font-weight: 800; }}
.hero {{ background: rgba(255,255,255,.70) !important; }}
.badge {{ color: #064E46 !important; font-weight: 800; background: rgba(255,255,255,.85) !important;
          border-color: rgba(6,78,70,.35) !important; }}

.section-label {{
    display: inline-block; color: #062925 !important; font-weight: 800 !important;
    background: rgba(255,255,255,.85); padding: 4px 10px; border-radius: 6px;
}}

.stButton > button {{ background: rgba(255,255,255,.90) !important; }}
.stButton > button p {{ color: #062925 !important; font-weight: 700 !important; }}
[data-testid="stFormSubmitButton"] button p {{ color: #FFFFFF !important; font-weight: 700 !important; }}

[data-testid="stSidebar"] > div:first-child {{ background: rgba(255,255,255,.72) !important; }}
[data-testid="stSidebar"] * {{ color: #0F1C1A; }}
[data-testid="stSidebar"] h3 {{ font-weight: 800 !important; }}
[data-testid="stMetricValue"] {{ color: #062925 !important; font-weight: 800 !important; }}
[data-testid="stMetricLabel"] p {{ font-weight: 700 !important; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: #26403C !important; font-weight: 600; }}

[data-testid="stTextInput"] input {{ color: #0F1C1A; font-weight: 600; background: rgba(255,255,255,.92); }}
[data-testid="stTextInput"] input::placeholder {{ color: #4A5A58; font-weight: 500; }}

.guide-card {{ background: rgba(255,255,255,.85) !important; }}
.guide-card .title {{ color: #062925 !important; font-weight: 800; }}
.guide-card .meta {{ color: #142624 !important; font-weight: 600; }}
.chip {{ color: #064E46 !important; font-weight: 800; background: rgba(255,255,255,.88) !important; }}
.source-row {{ background: rgba(255,255,255,.85) !important; }}
.source-row .name {{ color: #062925 !important; font-weight: 800; }}
.source-row .file {{ color: #26403C !important; font-weight: 600; }}
button[data-baseweb="tab"] p {{ font-weight: 800 !important; color: #062925 !important; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ background: rgba(255,255,255,.82) !important; }}
</style>
""",
    unsafe_allow_html=True,
)

if HAS_VIDEO:
    st.markdown(
        '<video id="bgvid" autoplay muted loop playsinline>'
        '<source src="app/static/background.mp4" type="video/mp4"></video>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- backend
@st.cache_resource(show_spinner="Connecting to the knowledge graph...")
def load_pipeline():
    import qa_pipeline
    return qa_pipeline


qa = load_pipeline()


@st.cache_data(ttl=3600, show_spinner=False)
def graph_stats():
    with qa.driver.session() as s:
        rows = s.run(
            "MATCH (n) RETURN labels(n)[0] AS type, count(*) AS count ORDER BY count DESC"
        ).data()
        rels = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
    return rows, rels


rows, rels = graph_stats()
total_nodes = sum(r["count"] for r in rows)


def pretty_pdf(pdf):
    """1725967365_scabies.pdf -> Scabies"""
    name = re.sub(r"^\d+_", "", pdf or "").replace(".pdf", "")
    name = re.sub(r"\b\d{6,8}\b", "", name)          # dates inside file names
    name = re.sub(r"[_\-]+", " ", name)
    return " ".join(name.split()).title()


STEP_LABELS = {
    "analyze": "Understanding the clinical question",
    "retrieve": "Locating and re-ranking ICMR guidelines",
    "build_context": "Collecting facts from the knowledge graph",
    "answer": "Composing a cited answer",
    "refuse": "No matching guideline found",
}


def run_pipeline(question):
    """Run the LangGraph agent step by step so the user can see progress."""
    state = {}
    with st.status("Analysing the question...", expanded=True) as status:
        for update in qa.app.stream({"question": question}, stream_mode="updates"):
            for node, delta in update.items():
                state.update(delta or {})
                status.write(STEP_LABELS.get(node, node))
        status.update(label="Analysis complete", state="complete", expanded=False)
    used = {int(n) for n in re.findall(r"\[(\d+)\]", state.get("answer", ""))}
    state["cited"] = [(n, src) for n, src in sorted(state.get("sources", {}).items()) if n in used]
    return state


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown("### :material/hub: Knowledge graph")
    c1, c2 = st.columns(2)
    c1.metric("Nodes", f"{total_nodes:,}")
    c2.metric("Relations", f"{rels:,}")
    with st.expander("Node types", icon=":material/account_tree:"):
        st.dataframe(rows, hide_index=True)

    st.divider()
    st.markdown("### :material/route: How it works")
    st.markdown(
        "1. **Understand**: Gemini maps the question to clinical terms and intent\n"
        "2. **Retrieve**: Neo4j full-text search over guideline names and statements\n"
        "3. **Re-rank**: Gemini selects the best-matching STW\n"
        "4. **Ground**: Cypher pulls doses, steps, referral criteria and red flags\n"
        "5. **Answer**: every statement is cited to the STW page"
    )
    st.divider()
    st.caption(
        "Source: 161 official ICMR Standard Treatment Workflows "
        "(Department of Health Research, MoHFW). For clinical decision support only."
    )

# ---------------------------------------------------------------- header
st.markdown(
    f"""
<div class="hero">
  <div>
    <div class="eyebrow">Clinical decision support</div>
    <h1>ICMR Clinical Guideline Assistant</h1>
    <p>Answers grounded in official ICMR Standard Treatment Workflows, retrieved through a
       Neo4j knowledge graph and cited to the source page.</p>
  </div>
  <div class="badges">
    <span class="badge">161 STWs</span>
    <span class="badge">{total_nodes:,} graph nodes</span>
    <span class="badge">Cited answers</span>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- quick queries
EXAMPLES = [
    ("Asthma: inhaler choice", ":material/pulmonology:",
     "What inhaler is advised for an adult with asthma symptoms more than twice a week?"),
    ("Dengue: when to refer", ":material/emergency:",
     "When should a child with dengue be referred?"),
    ("Newborn with seizures", ":material/child_care:",
     "A newborn baby is having fits. What should be done?"),
    ("DKA: initial management", ":material/bloodtype:",
     "How is diabetic ketoacidosis managed initially?"),
    ("Scabies: treatment", ":material/dermatology:",
     "What is the treatment for scabies?"),
    ("AKI: investigations", ":material/science:",
     "What investigations are needed for suspected acute kidney injury?"),
]

st.markdown('<div class="section-label">Common clinical queries</div>', unsafe_allow_html=True)
cols = st.columns(3)
for i, (label, icon, q) in enumerate(EXAMPLES):
    if cols[i % 3].button(label, icon=icon, key=f"ex{i}", help=q):
        st.session_state.q = q
        st.session_state.run = True

# ---------------------------------------------------------------- search
st.markdown('<div class="section-label">Ask a clinical question</div>', unsafe_allow_html=True)
with st.form("ask_form", border=True):
    st.text_input(
        "Clinical question", key="q", label_visibility="collapsed",
        placeholder="e.g. What is the first-line treatment for neonatal sepsis?",
    )
    submitted = st.form_submit_button(
        "Search guidelines", icon=":material/search:", type="primary"
    )

if (submitted or st.session_state.pop("run", False)) and st.session_state.get("q", "").strip():
    start = time.time()
    result = run_pipeline(st.session_state.q.strip())
    result["took"] = time.time() - start
    st.session_state.result = result


# ---------------------------------------------------------------- results
def render(res):
    guides = res.get("guidelines", [])
    analysis = res.get("analysis")
    cited = res.get("cited", [])

    if guides:
        g = guides[0]
        also = ""
        if len(guides) > 1:
            also = " · also consulted: " + ", ".join(html.escape(x["name"]) for x in guides[1:])
        st.markdown(
            f"""
<div class="guide-card">
  <div class="label">Guideline matched</div>
  <div class="title">{html.escape(g['name'])}</div>
  <div class="meta">ICMR Standard Treatment Workflow · {html.escape(g['pdf'] or '')}{also}</div>
</div>
""",
            unsafe_allow_html=True,
        )
    else:
        st.error(
            "No matching ICMR guideline was found for this question. "
            "The assistant does not answer outside the guidelines.",
            icon=":material/block:",
        )

    intent = analysis.intent.replace("_", " ") if analysis else "unknown"
    group = analysis.population if analysis and analysis.population else "not specified"
    st.markdown(
        f"""
<div class="chips">
  <span class="chip">Intent: {html.escape(intent)}</span>
  <span class="chip">Patient group: {html.escape(group)}</span>
  <span class="chip">Response time: {res.get('took', 0):.1f}s</span>
</div>
""",
        unsafe_allow_html=True,
    )

    tab_answer, tab_sources, tab_trace = st.tabs([
        ":material/clinical_notes: Answer",
        f":material/menu_book: Sources ({len(cited)})",
        ":material/account_tree: Pipeline trace",
    ])

    with tab_answer:
        with st.container(border=True):
            st.markdown(res.get("answer", "").replace("$", "\\$"))
        st.warning(
            "For clinical decision support only. Verify against the full ICMR STW "
            "and apply clinical judgement.",
            icon=":material/health_and_safety:",
        )

    with tab_sources:
        if cited:
            for n, src in cited:
                pdf, _, pages = src.partition(", page(s) ")
                st.markdown(
                    f"""
<div class="source-row">
  <span class="num">[{n}]</span><span class="name">{html.escape(pretty_pdf(pdf))}</span>
  <div class="file">{html.escape(pdf)} · page {html.escape(pages or '-')}</div>
</div>
""",
                    unsafe_allow_html=True,
                )
        else:
            st.info("No sources were cited for this response.", icon=":material/info:")

    with tab_trace:
        st.markdown("**1 · Question understanding (Gemini)**")
        if analysis:
            st.json({"conditions": analysis.conditions, "keywords": analysis.keywords,
                     "intent": analysis.intent, "population": analysis.population})
        else:
            st.caption("Question analysis unavailable; keyword search was used.")
        st.markdown("**2 · Guideline retrieval and re-ranking (Neo4j + Gemini)**")
        if guides:
            st.dataframe(
                [{"guideline": x["name"], "score": round(x["score"], 1), "file": x["pdf"]}
                 for x in guides],
                hide_index=True,
            )
        else:
            st.caption("No guideline passed the relevance threshold.")
        if res.get("context"):
            st.markdown("**3 · Facts passed to the language model (from the graph)**")
            st.code(res["context"][:6000], language=None)


if st.session_state.get("result"):
    render(st.session_state.result)
