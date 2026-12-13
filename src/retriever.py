import truststore
truststore.inject_into_ssl()

import os, re, time
from typing import List
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from neo4j import GraphDatabase
from google import genai
from google.genai import types

load_dotenv()
driver = GraphDatabase.driver(
    os.getenv("NEO4J_URI"),
    auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")),
    notifications_min_severity="OFF",          # hide deprecation warnings
)
client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
MODEL = os.getenv("GEMINI_MODEL")

# ---------- 1. Question understanding (Gemini) ----------
class QueryAnalysis(BaseModel):
    conditions: List[str] = Field(description=(
        "Medical conditions the question is about, in standard clinical terms, "
        "plus common synonyms/abbreviations. e.g. 'fits in newborn' -> 'neonatal seizures'"))
    keywords: List[str] = Field(description="Specific clinical terms: drugs, tests, symptoms, procedures")
    intent: str = Field(description=("one of: treatment, drug_dose, diagnosis, investigations, "
                                     "referral, red_flags, symptoms, prevention, general"))
    population: str = Field("", description="adult / child / neonate / pregnant / elderly, if stated")

ANALYZE_PROMPT = """Analyse this clinical question so it can be matched to the right
Indian ICMR Standard Treatment Workflow (STW).
Question: {q}"""

def analyze_question(question):
    for attempt in range(3):
        try:
            resp = client.models.generate_content(
                model=MODEL,
                contents=ANALYZE_PROMPT.format(q=question),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=QueryAnalysis, temperature=0),
            )
            return QueryAnalysis.model_validate_json(resp.text)
        except Exception as e:
            print(f"   (analysis retry {attempt + 1}: {e.__class__.__name__})")
            time.sleep(20)
    return None   # fall back to keyword-only search

# ---------- 2. Search helpers ----------
STOP = set("""what which when where who how why is are was were be the a an and or of for to in on
with by from at as does do did can could should would i my me patient patients child adult person
dose dosage treatment treat manage managed management first line given give used use best
refer referred referral higher centre center initially initial need needed suspected suspect
advise advised symptom symptoms week weeks day days time more than less having done""".split())

def clean(s):
    return re.sub(r"[^a-z0-9 ]", " ", s.lower())

def words(text):
    return [w for w in clean(text).split() if len(w) >= 3 and w not in STOP]


SPELLING = {"hemorrhage": "haemorrhage", "anemia": "anaemia", "pediatric": "paediatric",
            "edema": "oedema", "diarrhea": "diarrhoea", "hematuria": "haematuria",
            "esophag": "oesophag", "hemoglobin": "haemoglobin", "gynecolog": "gynaecolog",
            "orthopedic": "orthopaedic", "fetal": "foetal", "leukemia": "leukaemia",
            "hemolytic": "haemolytic", "hemoptysis": "haemoptysis"}

def with_variants(text):
    """Return the text plus its US<->UK spelling variants."""
    t = " ".join(clean(text).split())
    out = [t]
    for us, uk in SPELLING.items():
        if uk in t:
            out.append(t.replace(uk, us))
        elif us in t:
            out.append(t.replace(us, uk))
    return out


def name_query(question, analysis):
    parts = []
    if analysis and analysis.conditions:
        for c in analysis.conditions:
            for v in with_variants(c):
                if v:
                    parts.append(f'"{v}"^3')     # exact phrase, boosted
                    parts += words(v)
    else:
        for v in with_variants(question):
            parts += words(v)
    return " OR ".join(dict.fromkeys(parts))

def statement_query(question, analysis):
    terms = []
    for v in with_variants(question):
        terms += words(v)
    if analysis:
        for t in analysis.conditions + analysis.keywords:
            for v in with_variants(t):
                terms += words(v)
    return " OR ".join(dict.fromkeys(terms))

# ---------- 3. Find the right guideline(s) ----------

PEDS_WORDS = ("paediatric", "pediatric", "child", "children", "neonat", "newborn", "infant")

def population_factor(analysis, name, pdf):
    """Down-rank children's STWs for adult questions, boost them for child questions."""
    if not analysis or not analysis.population:
        return 1.0
    pop = analysis.population.lower()
    is_peds_doc = any(w in f"{name} {pdf or ''}".lower() for w in PEDS_WORDS)
    if any(w in pop for w in ("adult", "elderly", "pregnan")):
        return 0.5 if is_peds_doc else 1.0
    if any(w in pop for w in ("child", "neonat", "newborn", "infant", "paediatric", "pediatric")):
        return 1.3 if is_peds_doc else 1.0
    return 1.0

def find_guidelines(question, analysis=None, k=3):
    nq, sq = name_query(question, analysis), statement_query(question, analysis)
    ranked = {}
    with driver.session() as s:
        if nq:
            for r in s.run("""
                CALL db.index.fulltext.queryNodes('disease_name', $q) YIELD node, score
                WITH node, score LIMIT 15 WHERE node.in_stw = true
                MATCH (doc:Document)-[:COVERS]->(node)
                RETURN node.key AS key, node.name AS name, head(collect(doc.pdf)) AS pdf, score""", q=nq):
                e = ranked.setdefault(r["key"], {"name": r["name"], "pdf": r["pdf"], "name_score": 0.0, "stmts": []})
                e["name_score"] = max(e["name_score"], r["score"])
        if sq:
            for r in s.run("""
                CALL db.index.fulltext.queryNodes('statement_text', $q) YIELD node, score
                WITH node, score LIMIT 100
                MATCH (doc:Document)-[:HAS_CHUNK]->(c:Chunk)-[:HAS_STATEMENT]->(node)
                MATCH (c)-[:ABOUT]->(d:Disease)
                RETURN d.key AS key, d.name AS name, doc.pdf AS pdf, score""", q=sq):
                e = ranked.setdefault(r["key"], {"name": r["name"], "pdf": r["pdf"], "name_score": 0.0, "stmts": []})
                e["stmts"].append(r["score"])

    results = []
    for key, e in ranked.items():
        top3 = sum(sorted(e["stmts"], reverse=True)[:3])   # only best 3 statements count
        score = (5 * e["name_score"] + top3) * population_factor(analysis, e["name"], e["pdf"])
        results.append({"key": key, "name": e["name"], "pdf": e["pdf"], "score": score})        
    return sorted(results, key=lambda x: -x["score"])[:k]

# ---------- 3b. LLM re-ranking of candidate guidelines ----------
class Rerank(BaseModel):
    best: List[int] = Field(description="candidate numbers ordered from best to worst match")

RERANK_PROMPT = """A clinician asked: "{q}"
Patient group: {pop}

Which ICMR Standard Treatment Workflow below is the best source to answer this question?
Consider the condition, the patient group (adult vs child vs neonate) and the specific topic asked.

Candidates:
{cands}

Return the candidate numbers ordered from best to worst."""

def rerank(question, analysis, candidates):
    if len(candidates) < 2:
        return candidates
    cands = "\n".join(f"{i}. {c['name']}  (file: {c['pdf']})" for i, c in enumerate(candidates, 1))
    pop = analysis.population if analysis and analysis.population else "not stated"
    order = None
    for attempt in range(4):
        try:
            resp = client.models.generate_content(
                model=MODEL,
                contents=RERANK_PROMPT.format(q=question, pop=pop, cands=cands),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json", response_schema=Rerank, temperature=0),
            )
            order = Rerank.model_validate_json(resp.text).best
            break
        except Exception as e:
            print(f"   (rerank retry {attempt + 1}: {e.__class__.__name__}, waiting 20s)")
            time.sleep(20)
    if order is None:
        print("   (rerank skipped after retries)")
        return candidates
    seen, out = set(), []
    for i in order:
        if 1 <= i <= len(candidates) and i not in seen:
            seen.add(i)
            out.append(candidates[i - 1])
    out += [c for j, c in enumerate(candidates, 1) if j not in seen]   # keep any it skipped
    return out

def create_indexes():
    with driver.session() as s:
        s.run("CREATE FULLTEXT INDEX disease_name IF NOT EXISTS FOR (n:Disease) ON EACH [n.name]").consume()
        s.run("CREATE FULLTEXT INDEX statement_text IF NOT EXISTS FOR (n:Statement) ON EACH [n.text]").consume()
        s.run("CALL db.awaitIndexes(300)").consume()

# ---------- 4. Test ----------
if __name__ == "__main__":
    create_indexes()
    tests = [
        ("What inhaler is advised for an adult with asthma symptoms more than twice a week?", ["asthma"]),
        ("When should a child with dengue be referred to a higher centre?", ["dengue"]),
        ("Which antibiotics are used for sepsis in neonates?", ["neonat"]),
        ("How is diabetic ketoacidosis managed initially?", ["ketoacidosis"]),
        ("What investigations are needed for suspected acute kidney injury?", ["kidney"]),
        ("A newborn baby is having fits. What should be done?", ["seizure"]),
        ("A child is very thin with swelling of both feet. How to manage?", ["malnutrition"]),
        ("A woman is bleeding heavily after delivery. What are the first steps?", ["postpartum"]),
        
    ]
    correct = 0
    for q, expect in tests:
        a = analyze_question(q)
        top = find_guidelines(q, a)
        hit = bool(top) and any(x in top[0]["name"].lower() for x in expect)
        correct += hit
        print(f"\nQ: {q}")
        if a:
            print(f"   Gemini -> conditions={a.conditions} | intent={a.intent}")
        for i, t in enumerate(top, 1):
            print(f"   {i}. {t['name'][:45]:45} score={t['score']:.1f}")
        print("   ✅ correct" if hit else f"   ❌ expected one of {expect}")
        time.sleep(3)
    print(f"\nTop-1 accuracy: {correct}/{len(tests)}")