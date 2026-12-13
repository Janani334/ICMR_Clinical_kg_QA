import os, re, json, glob, sys
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()
driver = GraphDatabase.driver(
    os.getenv("NEO4J_URI"),
    auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")),
)
IN_DIR = "data/extracted_json"
MIN_LEN = 15      # ignore tiny fragments
JOIN_LEN = 60     # join broken flowchart lines until ~60 chars

def norm(s):
    return re.sub(r"\s+", " ", str(s).lower()).strip(" .,:;-•*\t")

DRUG_PREFIX = re.compile(r"^(inj|injection|tab|tablet|cap|capsule|syp|syrup)\.?\s+")
def norm_drug(s):
    return DRUG_PREFIX.sub("", norm(s)).strip()

def make_statements(text):
    out, buf = [], ""
    for line in text.splitlines():
        line = line.strip().strip("•●▪◦-* ").strip()
        if not line:
            continue
        buf = f"{buf} {line}".strip() if buf else line
        if len(buf) >= JOIN_LEN or buf.endswith((".", ":", ";", "?")):
            out.append(buf)
            buf = ""
    if buf:
        out.append(buf)
    return [s for s in out if len(s) >= MIN_LEN]

# entity fields in the JSON -> (Neo4j label, normaliser)
FIELDS = {
    "symptoms": ("Symptom", norm), "signs": ("Sign", norm),
    "risk_factors": ("RiskFactor", norm), "complications": ("Complication", norm),
    "procedures": ("Procedure", norm),
}

stmts, nexts, mentions = [], [], {}
for path in sorted(glob.glob(os.path.join(IN_DIR, "*.json"))):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    doc_id = os.path.basename(path).replace(".json", "")

    for ci, ch in enumerate(data["chunks"]):
        cid = f"{doc_id}::c{ci}"
        ex = ch["extraction"]

        # entities extracted from THIS chunk (label, key)
        ents = set()
        ents.add(("Disease", norm(ex["disease_name"].strip() or doc_id)))
        for field, (label, fn) in FIELDS.items():
            for item in ex.get(field, []):
                ents.add((label, fn(item)))
        for inv in ex.get("investigations", []):
            ents.add(("Investigation", norm(inv["name"])))
        for d in ex.get("drugs", []):
            ents.add(("Drug", norm_drug(d["name"])))
        ents = {(l, k) for l, k in ents if k and len(k) >= 4}

        prev = None
        for si, text in enumerate(make_statements(ch["text"])):
            sid = f"{cid}::st{si}"
            stmts.append({"id": sid, "chunk": cid, "idx": si, "text": text})
            if prev:
                nexts.append({"a": prev, "b": sid})
            prev = sid
            low = norm(text)
            for label, key in ents:
                if key in low:
                    mentions.setdefault(label, []).append({"sid": sid, "key": key})

total_mentions = sum(len(v) for v in mentions.values())
print(f"Statements to add : {len(stmts)}")
print(f"MENTIONS links    : {total_mentions}")
print(f"Expected total nodes ≈ 10040 + {len(stmts)} = {10040 + len(stmts)}")

if "--dry" in sys.argv:
    print("\n(dry run - nothing written)")
    sys.exit(0)

def run_batches(session, query, rows, size=500):
    for i in range(0, len(rows), size):
        session.run(query, rows=rows[i:i + size]).consume()

with driver.session() as s:
    s.run("CREATE CONSTRAINT IF NOT EXISTS FOR (n:Statement) REQUIRE n.id IS UNIQUE").consume()
    print("\nLoading statements...")
    run_batches(s, """UNWIND $rows AS r
        MATCH (c:Chunk {id:r.chunk})
        MERGE (st:Statement {id:r.id}) SET st.text=r.text, st.idx=r.idx
        MERGE (c)-[:HAS_STATEMENT]->(st)""", stmts)
    print("Linking statement order...")
    run_batches(s, """UNWIND $rows AS r
        MATCH (a:Statement {id:r.a}) MATCH (b:Statement {id:r.b})
        MERGE (a)-[:NEXT]->(b)""", nexts)
    for label, rows in mentions.items():
        print(f"Linking MENTIONS -> {label} ({len(rows)})...")
        run_batches(s, f"""UNWIND $rows AS r
            MATCH (st:Statement {{id:r.sid}}) MATCH (x:{label} {{key:r.key}})
            MERGE (st)-[:MENTIONS]->(x)""", rows)

    print("\n========== GRAPH SUMMARY ==========")
    total = 0
    for rec in s.run("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS c ORDER BY c DESC"):
        print(f"{rec['label']:20} {rec['c']:>7}")
        total += rec["c"]
    rels = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
    print(f"{'TOTAL NODES':20} {total:>7}")
    print(f"{'TOTAL RELATIONSHIPS':20} {rels:>7}")

driver.close()