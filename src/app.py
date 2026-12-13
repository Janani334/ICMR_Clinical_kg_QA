import base64
import html
import re
import time
import json
import uuid
from datetime import datetime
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
    BG = "transparent"   # the white page behind the video acts as a soft veil
VIDEO_CSS = """
#bgvid {
    position: fixed; inset: 0; width: 100vw; height: 100vh;
    object-fit: cover; z-index: -1; opacity: .72; pointer-events: none;
}
html, body { background: #FFFFFF; }
[data-testid="stAppViewContainer"], [data-testid="stMain"],
[data-testid="stMainBlockContainer"] { background: transparent; }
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
[data-testid="stSidebarContent"] {{
    background: rgba(255,255,255,.72);
    overflow-y: auto !important; overscroll-behavior: contain;
}}
[data-testid="stSidebar"] [data-testid="stMetricValue"] {{ font-size: 1.5rem !important; }}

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

/* ---------- chat layout ---------- */
[data-testid="stChatMessage"] {{
    background: rgba(255,255,255,.86); border: 1px solid rgba(255,255,255,.9);
    border-radius: 16px; padding: 14px 18px; margin-bottom: 12px;
    backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
    box-shadow: 0 6px 24px rgba(15,118,110,.08);
}}
[data-testid="stBottom"], [data-testid="stBottom"] > div, [data-testid="stBottomBlockContainer"] {{
    background: transparent !important;
}}
[data-testid="stChatInput"] {{
    background: rgba(255,255,255,.95) !important; border: 1.5px solid rgba(15,118,110,.35) !important;
    border-radius: 14px !important; box-shadow: 0 8px 30px rgba(15,118,110,.15);
}}
[data-testid="stChatInput"] textarea {{ color: #0F1C1A !important; font-weight: 600; }}
[data-testid="stBaseButton-primary"] p {{ color: #FFFFFF !important; font-weight: 700 !important; }}
[data-testid="stSidebar"] .stButton > button {{ justify-content: flex-start; text-align: left; }}
.side-group {{ font-size: .72rem; letter-spacing: .08em; text-transform: uppercase;
               color: #26403C !important; font-weight: 800; margin: .8rem 0 .3rem .2rem; }}
.chat-title {{ display: inline-block; background: rgba(255,255,255,.88); border-radius: 12px;
               padding: 10px 16px; font-size: 1.15rem; font-weight: 800; color: #062925 !important;
               margin-bottom: .8rem; box-shadow: 0 4px 18px rgba(15,118,110,.08); }}
.interp {{ font-size: .85rem; color: #26403C !important; font-weight: 600; margin-bottom: .4rem; }}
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
from google.genai import types  # noqa: E402  (after the pipeline import sets up SSL)

CHAT_FILTER = "NOT n:ChatUser AND NOT n:Chat AND NOT n:ChatMessage"


@st.cache_data(ttl=3600, show_spinner=False)
def graph_stats():
    """Knowledge-graph statistics (chat-history nodes are excluded)."""
    with qa.driver.session() as s:
        rows = s.run(f"MATCH (n) WHERE {CHAT_FILTER} "
                     "RETURN labels(n)[0] AS type, count(*) AS count ORDER BY count DESC").data()
        rels = s.run("MATCH (n)-[r]->() WHERE " + CHAT_FILTER +
                     " RETURN count(r) AS c").single()["c"]
    return rows, rels


rows, rels = graph_stats()
total_nodes = sum(r["count"] for r in rows)


# ---------------------------------------------------------------- chat storage (Neo4j)
@st.cache_resource(show_spinner=False)
def init_chat_store():
    with qa.driver.session() as s:
        s.run("CREATE CONSTRAINT IF NOT EXISTS FOR (u:ChatUser) REQUIRE u.id IS UNIQUE").consume()
        s.run("CREATE CONSTRAINT IF NOT EXISTS FOR (c:Chat) REQUIRE c.id IS UNIQUE").consume()
    return True


init_chat_store()


def list_chats(uid):
    with qa.driver.session() as s:
        return s.run("""MATCH (:ChatUser {id:$u})-[:HAS_CHAT]->(c:Chat)
                        RETURN c.id AS id, c.title AS title, c.updated AS updated
                        ORDER BY c.updated DESC LIMIT 40""", u=uid).data()


def create_chat(uid, title):
    cid = uuid.uuid4().hex[:12]
    with qa.driver.session() as s:
        s.run("""MERGE (u:ChatUser {id:$u})
                 CREATE (c:Chat {id:$c, title:$t, created:timestamp(), updated:timestamp()})
                 CREATE (u)-[:HAS_CHAT]->(c)""", u=uid, c=cid, t=title).consume()
    return cid


def load_messages(cid):
    with qa.driver.session() as s:
        rows = s.run("""MATCH (:Chat {id:$c})-[:HAS_MESSAGE]->(m:ChatMessage)
                        RETURN m.role AS role, m.content AS content, m.payload AS payload
                        ORDER BY m.idx""", c=cid).data()
    for r in rows:
        r["payload"] = json.loads(r["payload"]) if r.get("payload") else None
    return rows


def chat_title(cid):
    with qa.driver.session() as s:
        rec = s.run("MATCH (c:Chat {id:$c}) RETURN c.title AS t", c=cid).single()
    return rec["t"] if rec else None


def add_message(cid, idx, role, content, payload=None):
    with qa.driver.session() as s:
        s.run("""MATCH (c:Chat {id:$c})
                 CREATE (m:ChatMessage {idx:$i, role:$r, content:$content, payload:$p, ts:timestamp()})
                 CREATE (c)-[:HAS_MESSAGE]->(m)
                 SET c.updated = timestamp()""",
              c=cid, i=idx, r=role, content=content,
              p=json.dumps(payload) if payload else None).consume()


def delete_chat(cid):
    with qa.driver.session() as s:
        s.run("""MATCH (c:Chat {id:$c})
                 OPTIONAL MATCH (c)-[:HAS_MESSAGE]->(m)
                 DETACH DELETE m, c""", c=cid).consume()


# ---------------------------------------------------------------- helpers
def pretty_pdf(pdf):
    """1725967365_scabies.pdf -> Scabies"""
    name = re.sub(r"^\d+_", "", pdf or "").replace(".pdf", "")
    name = re.sub(r"\b\d{6,8}\b", "", name)
    name = re.sub(r"[_\-]+", " ", name)
    return " ".join(name.split()).title()


STEP_LABELS = {
    "analyze": "Understanding the clinical question",
    "retrieve": "Locating and re-ranking ICMR guidelines",
    "build_context": "Collecting facts from the knowledge graph",
    "answer": "Composing a cited answer",
    "refuse": "No matching guideline found",
}

FOLLOW_UP_WORDS = {"it", "its", "this", "that", "they", "them", "these", "those", "same",
                   "also", "and", "what about", "how about", "instead", "then", "there"}


def standalone_question(question, messages):
    """Rewrite a follow-up ('what about in children?') into a full question using the chat."""
    previous = [m["content"] for m in messages if m["role"] == "user"][-3:]
    words = set(re.findall(r"[a-z]+", question.lower()))
    looks_follow_up = len(question.split()) <= 8 or bool(words & FOLLOW_UP_WORDS) \
        or question.lower().startswith(("what about", "how about", "and "))
    if not previous or not looks_follow_up:
        return question
    prompt = ("Earlier questions in this conversation:\n"
              + "\n".join(f"- {p}" for p in previous)
              + f"\n\nFollow-up question: {question}\n\n"
              "Rewrite the follow-up as ONE standalone clinical question that names the condition "
              "it refers to. If it is already standalone, return it unchanged. "
              "Return only the question.")
    try:
        resp = qa.client.models.generate_content(
            model=qa.MODEL, contents=prompt,
            config=types.GenerateContentConfig(temperature=0))
        text = (resp.text or "").strip().strip('"')
        return text or question
    except Exception:
        return question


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
    cited = [[n, src] for n, src in sorted(state.get("sources", {}).items()) if n in used]
    a = state.get("analysis")
    return {
        "answer": state.get("answer", ""),
        "guidelines": [{"name": g["name"], "pdf": g["pdf"], "score": g["score"]}
                       for g in state.get("guidelines", [])],
        "cited": cited,
        "analysis": a.model_dump() if a is not None else None,
        "context": (state.get("context") or "")[:6000],
    }


def chat_markdown(title, messages):
    out = [f"# {title}", "", "_ICMR Clinical Guideline Assistant - exported chat_", ""]
    for m in messages:
        if m["role"] == "user":
            out += [f"## Q: {m['content']}", ""]
        else:
            p = m["payload"] or {}
            g = p.get("guidelines") or []
            out += [f"**Guideline:** {g[0]['name'] if g else 'none found'}", "", p.get("answer", ""), ""]
            if p.get("cited"):
                out += ["**Sources:**"] + [f"- [{n}] {src}" for n, src in p["cited"]] + [""]
    out.append("_Decision support only. Verify with the full ICMR STW._")
    return "\n".join(out)


# ---------------------------------------------------------------- render one answer
def render_answer(p, key):
    guides = p.get("guidelines") or []
    a = p.get("analysis")
    cited = p.get("cited") or []

    if p.get("interpreted") and p["interpreted"] != p.get("question"):
        st.markdown(f'<div class="interp">Interpreted as: {html.escape(p["interpreted"])}</div>',
                    unsafe_allow_html=True)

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
</div>""",
            unsafe_allow_html=True,
        )
    else:
        st.error("No matching ICMR guideline was found for this question. "
                 "The assistant does not answer outside the guidelines.", icon=":material/block:")

    intent = (a or {}).get("intent", "unknown").replace("_", " ") if a else "unknown"
    group = (a or {}).get("population") or "not specified"
    st.markdown(
        f"""
<div class="chips">
  <span class="chip">Intent: {html.escape(intent)}</span>
  <span class="chip">Patient group: {html.escape(group)}</span>
  <span class="chip">Response time: {p.get('took', 0):.1f}s</span>
</div>""",
        unsafe_allow_html=True,
    )

    tab_answer, tab_sources, tab_trace = st.tabs([
        ":material/clinical_notes: Answer",
        f":material/menu_book: Sources ({len(cited)})",
        ":material/account_tree: Pipeline trace",
    ])
    with tab_answer:
        st.markdown(p.get("answer", "").replace("$", "\\$"))
        st.caption("Decision support only. Verify against the full ICMR STW and apply clinical judgement.")
    with tab_sources:
        if cited:
            for n, src in cited:
                pdf, _, pages = src.partition(", page(s) ")
                st.markdown(
                    f"""
<div class="source-row">
  <span class="num">[{n}]</span><span class="name">{html.escape(pretty_pdf(pdf))}</span>
  <div class="file">{html.escape(pdf)} · page {html.escape(pages or '-')}</div>
</div>""",
                    unsafe_allow_html=True,
                )
        else:
            st.info("No sources were cited for this response.", icon=":material/info:")
    with tab_trace:
        st.markdown("**1 · Question understanding (Gemini)**")
        if a:
            st.json(a, expanded=False)
        else:
            st.caption("Question analysis unavailable; keyword search was used.")
        st.markdown("**2 · Guideline retrieval and re-ranking (Neo4j + Gemini)**")
        if guides:
            st.dataframe([{"guideline": x["name"], "score": round(x["score"], 1), "file": x["pdf"]}
                          for x in guides], hide_index=True, key=f"df_{key}")
        else:
            st.caption("No guideline passed the relevance threshold.")
        if p.get("context"):
            st.markdown("**3 · Facts passed to the language model (from the graph)**")
            st.code(p["context"], language=None)


# ---------------------------------------------------------------- who is this / which chat
# One shared history for everyone who opens the app (no login needed).
# Optional private history: open the app with ?u=your-own-name in the address.
uid = st.query_params.get("u") or "shared"

if "chat_id" not in st.session_state:
    st.session_state.chat_id = st.query_params.get("c")
chat_id = st.session_state.chat_id


def open_chat(cid):
    st.session_state.chat_id = cid
    if cid:
        st.query_params["c"] = cid
    elif "c" in st.query_params:
        del st.query_params["c"]


# ---------------------------------------------------------------- sidebar
def group_name(ms):
    if not ms:
        return "Older"
    days = (datetime.now() - datetime.fromtimestamp(ms / 1000)).days
    return "Today" if days < 1 else "Previous 7 days" if days < 7 else "Older"


with st.sidebar:
    if st.button("New chat", icon=":material/edit_square:", type="primary", width="stretch"):
        open_chat(None)
        st.rerun()

    chats = list_chats(uid)
    st.markdown("### :material/history: Recent")
    if not chats:
        st.caption("Your conversations will appear here.")
    current_group = None
    for c in chats:
        grp = group_name(c["updated"])
        if grp != current_group:
            st.markdown(f'<div class="side-group">{grp}</div>', unsafe_allow_html=True)
            current_group = grp
        col1, col2 = st.columns([5, 1], vertical_alignment="center")
        title = c["title"] if len(c["title"]) <= 34 else c["title"][:32] + "…"
        if col1.button(title, key=f"open_{c['id']}", icon=":material/chat_bubble:", width="stretch",
                       type="primary" if c["id"] == chat_id else "secondary", help=c["title"]):
            open_chat(c["id"])
            st.rerun()
        if col2.button("", key=f"del_{c['id']}", icon=":material/delete:", help="Delete this chat"):
            delete_chat(c["id"])
            if c["id"] == chat_id:
                open_chat(None)
            st.rerun()

    st.divider()
    with st.expander("Knowledge graph", icon=":material/hub:"):
        st.metric("Nodes", f"{total_nodes:,}")
        st.metric("Relationships", f"{rels:,}")
        st.markdown("\n".join(["| Node type | Count |", "|---|---:|"] +
                               [f"| {r['type']} | {r['count']:,} |" for r in rows]))
    with st.expander("How it works", icon=":material/route:"):
        st.markdown(
            "1. **Understand**: Gemini maps the question to clinical terms and intent\n"
            "2. **Retrieve**: Neo4j full-text search over guideline names and statements\n"
            "3. **Re-rank**: Gemini selects the best-matching STW\n"
            "4. **Ground**: Cypher pulls doses, steps, referral criteria and red flags\n"
            "5. **Answer**: every statement is cited to the STW page"
        )
    st.caption("Chats are saved automatically and stay here until you delete them.")
    st.caption("Source: 161 official ICMR Standard Treatment Workflows (DHR, MoHFW). "
               "For clinical decision support only.")


# ---------------------------------------------------------------- main area
messages = load_messages(chat_id) if chat_id else []
if chat_id and not messages and chat_title(chat_id) is None:   # chat was deleted / bad link
    open_chat(None)
    chat_id = None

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

if not messages:
    st.markdown(
        f"""
<div class="hero">
  <div>
    <div class="eyebrow">Clinical decision support</div>
    <h1>ICMR Clinical Guideline Assistant</h1>
    <p>Ask a clinical question. Answers come only from official ICMR Standard Treatment
       Workflows, found through a Neo4j knowledge graph and cited to the source page.</p>
  </div>
  <div class="badges">
    <span class="badge">161 STWs</span>
    <span class="badge">{total_nodes:,} graph nodes</span>
    <span class="badge">Cited answers</span>
  </div>
</div>""",
        unsafe_allow_html=True,
    )
    st.markdown('<div class="section-label">Try a common clinical query</div>', unsafe_allow_html=True)
    cols = st.columns(3)
    for i, (label, icon, q) in enumerate(EXAMPLES):
        if cols[i % 3].button(label, icon=icon, key=f"ex{i}", help=q):
            st.session_state.pending = q
else:
    top1, top2 = st.columns([4, 1.3], vertical_alignment="center")
    title = chat_title(chat_id) or "Conversation"
    top1.markdown(f'<div class="chat-title">{html.escape(title)}</div>', unsafe_allow_html=True)
    top2.download_button("Download chat", chat_markdown(title, messages),
                         file_name="icmr_chat.md", mime="text/markdown",
                         icon=":material/download:", width="stretch")
    for i, m in enumerate(messages):
        if m["role"] == "user":
            with st.chat_message("user", avatar=":material/person:"):
                st.markdown(m["content"])
        else:
            with st.chat_message("assistant", avatar=":material/stethoscope:"):
                render_answer(m["payload"] or {}, key=f"{chat_id}_{i}")

# ---------------------------------------------------------------- ask
typed = st.chat_input("Ask a clinical question, e.g. What is the first-line treatment for neonatal sepsis?")
question = (typed or st.session_state.pop("pending", None) or "").strip()

if question:
    if not chat_id:
        chat_id = create_chat(uid, question[:80])
        open_chat(chat_id)
        messages = []
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(question)
    with st.chat_message("assistant", avatar=":material/stethoscope:"):
        start = time.time()
        interpreted = standalone_question(question, messages)
        payload = run_pipeline(interpreted)
        payload.update({"question": question, "interpreted": interpreted,
                        "took": time.time() - start})
        render_answer(payload, key=f"{chat_id}_new")
    add_message(chat_id, len(messages), "user", question)
    add_message(chat_id, len(messages) + 1, "assistant", payload["answer"], payload)
    st.rerun()
