import os, re, json, glob, sys
from collections import defaultdict
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()
driver = GraphDatabase.driver(
    os.getenv("NEO4J_URI"),
    auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")),
)
IN_DIR = "data/extracted_json"

# ---------- helpers ----------
def norm(s):
    return re.sub(r"\s+", " ", str(s).lower()).strip(" .,:;-•*\t")

DRUG_PREFIX = re.compile(r"^(inj|injection|tab|tablet|cap|capsule|syp|syrup)\.?\s+")
def norm_drug(s):
    return DRUG_PREFIX.sub("", norm(s)).strip()

def care_level(s):
    s = (s or "").lower()
    for lvl in ("primary", "secondary", "tertiary"):
        if lvl in s:
            return lvl.title()
    return None

def run_batches(session, query, rows, size=300):
    for i in range(0, len(rows), size):
        session.run(query, rows=rows[i:i + size]).consume()

CONCEPTS = {   # shared nodes (merged across diseases)
    "symptoms": ("Symptom", "HAS_SYMPTOM"),
    "signs": ("Sign", "HAS_SIGN"),
    "risk_factors": ("RiskFactor", "HAS_RISK_FACTOR"),
    "complications": ("Complication", "HAS_COMPLICATION"),
    "procedures": ("Procedure", "MAY_REQUIRE"),
}
STATEMENTS = {  # disease-specific statement nodes
    "referral_criteria": ("ReferralCriterion", "REFER_IF"),
    "red_flags": ("RedFlag", "HAS_RED_FLAG"),
    "patient_advice": ("PatientAdvice", "HAS_ADVICE"),
}

# ---------- 1. read all JSON into rows ----------
docs, chunks, investigations, icds, regimens, steps, nexts, diffs = [], [], [], [], [], [], [], []
diseases = {}
concepts, statements = defaultdict(list), defaultdict(list)

for path in sorted(glob.glob(os.path.join(IN_DIR, "*.json"))):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    doc_id = os.path.basename(path).replace(".json", "")
    docs.append({"id": doc_id, "pdf": data["source_pdf"]})

    for ci, ch in enumerate(data["chunks"]):
        ex = ch["extraction"]
        cid = f"{doc_id}::c{ci}"
        dname = ex["disease_name"].strip() or doc_id
        dk = norm(dname)
        if dk not in diseases:
            diseases[dk] = {"key": dk, "name": dname,
                            "specialty": ex["specialty"].strip().title() or "General"}
        chunks.append({"id": cid, "doc": doc_id, "idx": ci, "disease": dk,
                       "pages": ",".join(map(str, ch["pages"])), "text": ch["text"]})

        for field, (label, rel) in CONCEPTS.items():
            for item in ex.get(field, []):
                k = norm(item)
                if k and len(k) <= 200:
                    concepts[(label, rel)].append(
                        {"disease": dk, "key": k, "name": item.strip(), "chunk": cid})

        for inv in ex.get("investigations", []):
            k = norm(inv["name"])
            if k:
                investigations.append({"disease": dk, "key": k, "name": inv["name"].strip(),
                                       "purpose": inv.get("purpose", ""),
                                       "care": care_level(inv.get("care_level")), "chunk": cid})

        for code in ex.get("icd_codes", []):
            if code.strip():
                icds.append({"disease": dk, "code": code.strip().upper()})

        for di, d in enumerate(ex.get("drugs", [])):
            k = norm_drug(d["name"])
            if k:
                regimens.append({"id": f"{cid}::d{di}", "disease": dk, "chunk": cid,
                                 "drug": k, "drug_name": d["name"].strip(),
                                 "dose": d.get("dose", ""), "route": d.get("route", ""),
                                 "frequency": d.get("frequency", ""), "duration": d.get("duration", ""),
                                 "indication": d.get("indication", ""), "population": d.get("population", "")})

        prev = None
        for si, s in enumerate(sorted(ex.get("treatment_steps", []), key=lambda s: s["order"])):
            sid = f"{cid}::s{si}"
            steps.append({"id": sid, "disease": dk, "chunk": cid, "order": s["order"],
                          "action": s["action"], "care": care_level(s.get("care_level"))})
            if prev:
                nexts.append({"a": prev, "b": sid})
            prev = sid

        for field, (label, rel) in STATEMENTS.items():
            for si, item in enumerate(ex.get(field, [])):
                if item.strip():
                    statements[(label, rel)].append(
                        {"id": f"{cid}::{label}{si}", "disease": dk, "text": item.strip(), "chunk": cid})

        for dd in ex.get("differential_diagnoses", []):
            k = norm(dd)
            if k and k != dk:
                diffs.append({"disease": dk, "key": k, "name": dd.strip()})

print(f"Read {len(docs)} documents, {len(chunks)} chunks, {len(diseases)} diseases")

# ---------- 2. write to Neo4j ----------
with driver.session() as s:
    if "--reset" in sys.argv:
        print("Deleting old graph...")
        s.run("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 1000 ROWS").consume()

    print("Creating constraints...")
    for label, prop in [("Disease", "key"), ("Specialty", "name"), ("Document", "id"), ("Chunk", "id"),
                        ("Symptom", "key"), ("Sign", "key"), ("RiskFactor", "key"), ("Complication", "key"),
                        ("Procedure", "key"), ("Investigation", "key"), ("Drug", "key"), ("ICDCode", "code"),
                        ("CareLevel", "name"), ("DrugRegimen", "id"), ("TreatmentStep", "id"),
                        ("ReferralCriterion", "id"), ("RedFlag", "id"), ("PatientAdvice", "id")]:
        s.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{prop} IS UNIQUE").consume()

    print("Loading diseases & specialties...")
    run_batches(s, """UNWIND $rows AS r
        MERGE (d:Disease {key:r.key}) SET d.name=r.name, d.in_stw=true
        MERGE (sp:Specialty {name:r.specialty}) MERGE (d)-[:BELONGS_TO]->(sp)""", list(diseases.values()))

    print("Loading documents & chunks...")
    run_batches(s, """UNWIND $rows AS r MERGE (d:Document {id:r.id})
        SET d.pdf=r.pdf, d.source='ICMR Standard Treatment Workflow'""", docs)
    run_batches(s, """UNWIND $rows AS r
        MATCH (doc:Document {id:r.doc}) MATCH (d:Disease {key:r.disease})
        MERGE (c:Chunk {id:r.id}) SET c.text=r.text, c.pages=r.pages, c.idx=r.idx
        MERGE (doc)-[:HAS_CHUNK]->(c) MERGE (c)-[:ABOUT]->(d) MERGE (doc)-[:COVERS]->(d)""", chunks, size=50)

    for (label, rel), rows in concepts.items():
        print(f"Loading {label} ({len(rows)} links)...")
        run_batches(s, f"""UNWIND $rows AS r
            MATCH (d:Disease {{key:r.disease}}) MATCH (c:Chunk {{id:r.chunk}})
            MERGE (x:{label} {{key:r.key}}) ON CREATE SET x.name=r.name
            MERGE (d)-[:{rel}]->(x) MERGE (x)-[:MENTIONED_IN]->(c)""", rows)

    print(f"Loading Investigation ({len(investigations)} links)...")
    run_batches(s, """UNWIND $rows AS r
        MATCH (d:Disease {key:r.disease}) MATCH (c:Chunk {id:r.chunk})
        MERGE (x:Investigation {key:r.key}) ON CREATE SET x.name=r.name
        MERGE (d)-[rel:DIAGNOSED_BY]->(x) SET rel.purpose=r.purpose
        MERGE (x)-[:MENTIONED_IN]->(c)
        WITH x, r WHERE r.care IS NOT NULL
        MERGE (l:CareLevel {name:r.care}) MERGE (x)-[:AVAILABLE_AT]->(l)""", investigations)

    print(f"Loading ICD codes ({len(icds)})...")
    run_batches(s, """UNWIND $rows AS r MATCH (d:Disease {key:r.disease})
        MERGE (i:ICDCode {code:r.code}) MERGE (d)-[:HAS_ICD]->(i)""", icds)

    print(f"Loading DrugRegimen + Drug ({len(regimens)})...")
    run_batches(s, """UNWIND $rows AS r
        MATCH (d:Disease {key:r.disease}) MATCH (c:Chunk {id:r.chunk})
        MERGE (g:Drug {key:r.drug}) ON CREATE SET g.name=r.drug_name
        MERGE (x:DrugRegimen {id:r.id})
        SET x.drug_name=r.drug_name, x.dose=r.dose, x.route=r.route, x.frequency=r.frequency,
            x.duration=r.duration, x.indication=r.indication, x.population=r.population
        MERGE (d)-[:TREATED_WITH]->(x) MERGE (x)-[:USES_DRUG]->(g) MERGE (x)-[:FROM_CHUNK]->(c)""", regimens)

    print(f"Loading TreatmentStep ({len(steps)})...")
    run_batches(s, """UNWIND $rows AS r
        MATCH (d:Disease {key:r.disease}) MATCH (c:Chunk {id:r.chunk})
        MERGE (x:TreatmentStep {id:r.id}) SET x.order=r.order, x.action=r.action
        MERGE (d)-[:HAS_STEP]->(x) MERGE (x)-[:FROM_CHUNK]->(c)
        WITH x, r WHERE r.care IS NOT NULL
        MERGE (l:CareLevel {name:r.care}) MERGE (x)-[:AT_CARE_LEVEL]->(l)""", steps)
    run_batches(s, """UNWIND $rows AS r
        MATCH (a:TreatmentStep {id:r.a}) MATCH (b:TreatmentStep {id:r.b})
        MERGE (a)-[:NEXT_STEP]->(b)""", nexts)

    for (label, rel), rows in statements.items():
        print(f"Loading {label} ({len(rows)})...")
        run_batches(s, f"""UNWIND $rows AS r
            MATCH (d:Disease {{key:r.disease}}) MATCH (c:Chunk {{id:r.chunk}})
            MERGE (x:{label} {{id:r.id}}) SET x.text=r.text
            MERGE (d)-[:{rel}]->(x) MERGE (x)-[:FROM_CHUNK]->(c)""", rows)

    print(f"Loading differential diagnoses ({len(diffs)})...")
    run_batches(s, """UNWIND $rows AS r MATCH (d:Disease {key:r.disease})
        MERGE (o:Disease {key:r.key}) ON CREATE SET o.name=r.name, o.in_stw=false
        MERGE (d)-[:DIFFERENTIAL_DIAGNOSIS]->(o)""", diffs)

    # ---------- 3. report ----------
    print("\n========== GRAPH SUMMARY ==========")
    total = 0
    for rec in s.run("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS c ORDER BY c DESC"):
        print(f"{rec['label']:20} {rec['c']:>7}")
        total += rec["c"]
    rels = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
    print(f"{'TOTAL NODES':20} {total:>7}")
    print(f"{'TOTAL RELATIONSHIPS':20} {rels:>7}")

driver.close()