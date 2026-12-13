import re, time
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from google.genai import types
from retriever import analyze_question, find_guidelines, rerank, statement_query, driver, client, MODEL

MIN_SCORE = 50        # below this -> "not covered" (no guessing)
SECOND_RATIO = 0.6    # also use 2nd guideline if it scores >= 60% of the best
LIMIT = 25            # max facts per section

# ---------- Cypher: facts for one disease, each linked to its source chunk ----------
QUERIES = {
    "Drug regimens": """
        MATCH (:Disease {key:$k})-[:TREATED_WITH]->(r:DrugRegimen)-[:FROM_CHUNK]->(c:Chunk)
        RETURN c.id AS chunk,
          r.drug_name + ': ' + coalesce(r.dose,'') + ' ' + coalesce(r.route,'') + ' ' +
          coalesce(r.frequency,'') + ' ' + coalesce(r.duration,'') +
          CASE WHEN r.indication <> '' THEN ' | for: ' + r.indication ELSE '' END +
          CASE WHEN r.population <> '' THEN ' | population: ' + r.population ELSE '' END AS fact""",
    "Treatment steps (in order)": """
        MATCH (:Disease {key:$k})-[:HAS_STEP]->(s:TreatmentStep)-[:FROM_CHUNK]->(c:Chunk)
        OPTIONAL MATCH (s)-[:AT_CARE_LEVEL]->(l:CareLevel)
        RETURN c.id AS chunk, toString(s.order) + '. ' + s.action +
          CASE WHEN l IS NULL THEN '' ELSE ' [' + l.name + ' care]' END AS fact
        ORDER BY c.id, s.order""",
    "Investigations": """
        MATCH (d:Disease {key:$k})-[r:DIAGNOSED_BY]->(i:Investigation)-[:MENTIONED_IN]->(c:Chunk)-[:ABOUT]->(d)
        RETURN DISTINCT c.id AS chunk,
          i.name + CASE WHEN r.purpose <> '' THEN ' (' + r.purpose + ')' ELSE '' END AS fact""",
    "Refer when": """MATCH (:Disease {key:$k})-[:REFER_IF]->(x)-[:FROM_CHUNK]->(c:Chunk)
        RETURN c.id AS chunk, x.text AS fact""",
    "Red flags": """MATCH (:Disease {key:$k})-[:HAS_RED_FLAG]->(x)-[:FROM_CHUNK]->(c:Chunk)
        RETURN c.id AS chunk, x.text AS fact""",
    "Symptoms": """MATCH (d:Disease {key:$k})-[:HAS_SYMPTOM]->(x)-[:MENTIONED_IN]->(c:Chunk)-[:ABOUT]->(d)
        RETURN DISTINCT c.id AS chunk, x.name AS fact""",
    "Signs": """MATCH (d:Disease {key:$k})-[:HAS_SIGN]->(x)-[:MENTIONED_IN]->(c:Chunk)-[:ABOUT]->(d)
        RETURN DISTINCT c.id AS chunk, x.name AS fact""",
    "Complications": """MATCH (d:Disease {key:$k})-[:HAS_COMPLICATION]->(x)-[:MENTIONED_IN]->(c:Chunk)-[:ABOUT]->(d)
        RETURN DISTINCT c.id AS chunk, x.name AS fact""",
    "Patient advice": """MATCH (:Disease {key:$k})-[:HAS_ADVICE]->(x)-[:FROM_CHUNK]->(c:Chunk)
        RETURN c.id AS chunk, x.text AS fact""",
}

# the most relevant exact lines (with the line before & after for context)
LINES_Q = """
    CALL db.index.fulltext.queryNodes('statement_text', $q) YIELD node, score
    WITH node, score LIMIT 300
    MATCH (c:Chunk)-[:HAS_STATEMENT]->(node) WHERE (c)-[:ABOUT]->(:Disease {key:$k})
    OPTIONAL MATCH (p:Statement)-[:NEXT]->(node)
    OPTIONAL MATCH (node)-[:NEXT]->(n:Statement)
    RETURN c.id AS chunk, coalesce(p.text,'') + ' ' + node.text + ' ' + coalesce(n.text,'') AS fact, score
    ORDER BY score DESC LIMIT 8"""

# which sections to show first for each intent
INTENT_ORDER = {
    "drug_dose": ["Drug regimens"],
    "treatment": ["Treatment steps (in order)", "Drug regimens"],
    "investigations": ["Investigations"],
    "diagnosis": ["Symptoms", "Signs", "Investigations"],
    "referral": ["Refer when", "Red flags"],
    "red_flags": ["Red flags", "Refer when"],
    "symptoms": ["Symptoms", "Signs"],
    "prevention": ["Patient advice"],
}

ANSWER_PROMPT = """You are a clinical decision-support assistant for doctors in India.
Answer the question using ONLY the facts from official ICMR Standard Treatment Workflows (STWs) below.

Rules:
- Use only these facts. Do not add outside medical knowledge.
- Copy drug names, doses, routes and frequencies exactly as written.
- After every statement, cite its source number like [2].
- If a care level (primary/secondary/tertiary) is given, mention it.
- If the facts do not answer the question, say: "The ICMR STWs retrieved do not cover this specific point."
- Never move a dose or schedule from one indication to another (e.g. crusted vs ordinary scabies, adult vs child).
- If a structured fact and a "Most relevant guideline line" disagree, follow the guideline line.
- Be concise: short headings and bullet points.

QUESTION: {question}
PATIENT GROUP: {population}

ICMR STW FACTS:
{context}
"""

# ---------- LangGraph state & nodes ----------
class QAState(TypedDict, total=False):
    question: str
    analysis: object
    guidelines: list
    context: str
    sources: list
    answer: str

def node_analyze(state):
    return {"analysis": analyze_question(state["question"])}

def node_retrieve(state):
    a = state.get("analysis")
    top = find_guidelines(state["question"], a, k=5)
    if not top or top[0]["score"] < MIN_SCORE:      # nothing relevant -> refuse
        return {"guidelines": []}
    best_score = top[0]["score"]
    top = rerank(state["question"], a, top)          # Gemini picks the best source
    chosen = [top[0]]
    if len(top) > 1 and top[1]["score"] >= SECOND_RATIO * best_score:
        chosen.append(top[1])
    return {"guidelines": chosen}

def route_after_retrieve(state):
    return "build_context" if state.get("guidelines") else "refuse"

def node_build_context(state):
    a = state.get("analysis")
    intent = a.intent if a else "general"
    q = statement_query(state["question"], a)
    first = INTENT_ORDER.get(intent, [])
    order = first + [s for s in QUERIES if s not in first]

    src_index = {}
    def cite(chunk):
        if chunk not in src_index:
            src_index[chunk] = len(src_index) + 1
        return src_index[chunk]

    parts = []
    with driver.session() as s:
        for g in state["guidelines"]:
            parts.append(f"\n##### GUIDELINE: {g['name']} (ICMR STW)")
            if q:
                rows = s.run(LINES_Q, q=q, k=g["key"]).data()
                if rows:
                    parts.append("\n### Most relevant guideline lines")
                    parts += [f"- {r['fact'].strip()} [{cite(r['chunk'])}]" for r in rows]
            for sec in order:
                rows = [r for r in s.run(QUERIES[sec], k=g["key"]).data() if r["fact"]][:LIMIT]
                if rows:
                    parts.append(f"\n### {sec}")
                    parts += [f"- {r['fact'].strip()} [{cite(r['chunk'])}]" for r in rows]
        meta = {r["id"]: r for r in s.run("""
            UNWIND $ids AS id MATCH (doc:Document)-[:HAS_CHUNK]->(c:Chunk {id:id})
            RETURN id, doc.pdf AS pdf, c.pages AS pages""", ids=list(src_index)).data()}

    sources = {n: f"{meta[c]['pdf']}, page(s) {meta[c]['pages']}"
               for c, n in src_index.items() if c in meta}
    return {"context": "\n".join(parts), "sources": sources}

def node_answer(state):
    a = state.get("analysis")
    prompt = ANSWER_PROMPT.format(
        question=state["question"],
        population=(a.population if a and a.population else "not specified"),
        context=state["context"])
    for attempt in range(5):
        try:
            resp = client.models.generate_content(
                model=MODEL, contents=prompt,
                config=types.GenerateContentConfig(temperature=0.1))
            return {"answer": resp.text}
        except Exception as e:
            print(f"   (answer retry {attempt + 1}: {e.__class__.__name__})")
            time.sleep(15)
    return {"answer": "Sorry, the answer could not be generated right now. Please retry."}

def node_refuse(state):
    return {"answer": ("I could not find an ICMR Standard Treatment Workflow that covers this "
                       "question, so I will not guess. Try rephrasing with the condition name."),
            "sources": {}}

# ---------- Build the graph ----------
g = StateGraph(QAState)
g.add_node("analyze", node_analyze)
g.add_node("retrieve", node_retrieve)
g.add_node("build_context", node_build_context)
g.add_node("answer", node_answer)
g.add_node("refuse", node_refuse)
g.add_edge(START, "analyze")
g.add_edge("analyze", "retrieve")
g.add_conditional_edges("retrieve", route_after_retrieve, ["build_context", "refuse"])
g.add_edge("build_context", "answer")
g.add_edge("answer", END)
g.add_edge("refuse", END)
app = g.compile()

def ask(question):
    out = app.invoke({"question": question})
    used = {int(n) for n in re.findall(r"\[(\d+)\]", out.get("answer", ""))}
    out["cited_sources"] = [f"[{n}] {src}" for n, src in sorted(out.get("sources", {}).items()) if n in used]
    return out

# ---------- Command-line chat ----------
if __name__ == "__main__":
    print("ICMR Clinical Q&A  (type 'exit' to quit)\n")
    while True:
        q = input("❓ Question: ").strip()
        if not q or q.lower() in ("exit", "quit"):
            break
        t = time.time()
        out = ask(q)
        names = ", ".join(x["name"] for x in out.get("guidelines", [])) or "none"
        print(f"\n📚 Guideline(s): {names}")
        print("\n💬 Answer:\n" + out["answer"])
        if out["cited_sources"]:
            print("\n🔗 Sources:")
            for s in out["cited_sources"]:
                print("   " + s)
        print("\n⚠️ Decision support only - verify with the full ICMR STW.")
        print(f"⏱ {time.time() - t:.1f}s\n" + "-" * 60)