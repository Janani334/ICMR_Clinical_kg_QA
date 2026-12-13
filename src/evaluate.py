import csv, sys, time
from retriever import analyze_question, find_guidelines, rerank
from qa_pipeline import MIN_SCORE, ask

# (question, acceptable substrings of the correct STW PDF filename)
EVAL = [
    ("Which controller inhaler is recommended for an adult asthmatic with daily symptoms?", ["asthma"]),
    ("How should an acute exacerbation of COPD be managed?", ["chronic_obstructive"]),
    ("What are the indications for non-invasive ventilation in acute respiratory failure?", ["respiratory_failure"]),
    ("Which antibiotic is used for community acquired pneumonia in adults?", ["acute_respiratory_infections"]),
    ("What is the first-line medication for moderate depression?", ["depression"]),
    ("How is alcohol withdrawal managed?", ["alcohol"]),
    ("What antipsychotic is advised for a first episode of psychosis?", ["psychosis"]),
    ("What are the danger signs of severe pneumonia in a child?", ["severe_pneumonia"]),
    ("How much ORS should a child with some dehydration get?", ["diarrhea"]),
    ("What fluid is given to a child with dengue shock?", ["dengue"]),
    ("What is the time window for thrombolysis in acute ischemic stroke?", ["stroke"]),
    ("Which drug is used to stop status epilepticus?", ["epilepsy"]),
    ("What are the red flags in a patient with headache?", ["headache"]),
    ("How to manage a nose bleed in the emergency?", ["epistaxis"]),
    ("When are antibiotics needed for a sore throat?", ["pharyngitis"]),
    ("How is a discharging ear managed?", ["otorrhoea"]),
    ("When does a newborn with jaundice need phototherapy?", ["neonatal_jaundice"]),
    ("What is the treatment of low blood sugar in a newborn?", ["hypoglycemia"]),
    ("A child is very thin with swelling of both feet. How to manage?", ["malnutrition"]),
    ("What is the treatment for scabies?", ["scabies"]),
    ("How is plaque psoriasis treated?", ["psoriasis"]),
    ("What treatment options exist for vitiligo?", ["vitiligo"]),
    ("What is the first oral drug for newly diagnosed type 2 diabetes?", ["diabetes_mellitus_type_2"]),
    ("What is the starting dose of levothyroxine in hypothyroidism?", ["hypothyroidism"]),
    ("How should a patient with low serum sodium be approached?", ["hyponatremia"]),
    ("How is an upper GI bleed initially managed?", ["gastrointestinal_bleed"]),
    ("What investigation confirms acute appendicitis?", ["appendicitis"]),
    ("When is cholecystectomy recommended for gall stones?", ["gall_stone"]),
    ("How is an infected diabetic foot ulcer managed?", ["diabetic_foot"]),
    ("What investigations are needed for a woman with a breast lump?", ["breast_cancer"]),
    ("What is the first-line treatment for primary open angle glaucoma?", ["glaucoma"]),
    ("When is cataract surgery indicated?", ["cataract"]),
    ("When should a patient with head injury get a CT scan?", ["head_injury"]),
    ("How is acute low back pain managed?", ["low_back_pain"]),
    ("What is the first-line drug for hypertension in adults?", ["hypertension"]),
    ("What are the causes and investigations of acute kidney injury?", ["acutekidneyinjury"]),
    ("Which antibiotic is used for an uncomplicated urinary tract infection?", ["_uti"]),
    ("How are kidney stones smaller than 5 mm managed?", ["renalandureteric"]),
    ("A woman is bleeding heavily after delivery. What are the first steps?", ["postpartumhaemorrhage"]),
    ("How is tuberculous meningitis treated in adults?", ["tbm", "ptb_eptb"]),
    ("What is the treatment for Kawasaki disease?", ["kawasaki"]),
    ("How is acute rheumatic fever diagnosed?", ["rheumatic"]),
]
OUT_OF_SCOPE = [
    "What is the capital of France?",
    "How do I fix a flat bicycle tyre?",
    "Who won the cricket world cup?",
]

def rank(results, expect):
    for i, r in enumerate(results, 1):
        if r["pdf"] and any(e in r["pdf"].lower() for e in expect):
            return i
    return None

check_answers = "--answers" in sys.argv
rows = []
print(f"Evaluating {len(EVAL)} clinical questions...\n")
for n, (q, expect) in enumerate(EVAL, 1):
    a = analyze_question(q)
    ours = rerank(q, a, find_guidelines(q, a, k=5))[:3]
    base = find_guidelines(q, None, k=3)
    r_ours, r_base = rank(ours, expect), rank(base, expect)
    row = {"question": q, "expected": "|".join(expect),
           "ours_top1": ours[0]["pdf"] if ours else "", "ours_rank": r_ours or "",
           "baseline_top1": base[0]["pdf"] if base else "", "baseline_rank": r_base or ""}

    if check_answers:
        out = ask(q)
        cited = " ".join(out.get("cited_sources", [])).lower()
        row["answered"] = bool(out.get("guidelines"))
        row["cites_correct_stw"] = any(e in cited for e in expect)

    rows.append(row)
    mark = "✅" if r_ours == 1 else ("🟡" if r_ours else "❌")
    print(f"{n:2}. {mark} ours={r_ours or '-'} base={r_base or '-'}  {q[:60]}")
    time.sleep(5)

print("\nChecking out-of-scope refusals...")
refused = 0
for q in OUT_OF_SCOPE:
    top = find_guidelines(q, analyze_question(q), k=1)
    ok = not top or top[0]["score"] < MIN_SCORE
    refused += ok
    print(f"   {'✅ refused' if ok else '❌ answered'}  {q}")
    time.sleep(2)

# ---------- metrics ----------
N = len(rows)
def pct(x): return f"{100 * x / N:.1f}%"
ours_t1 = sum(r["ours_rank"] == 1 for r in rows)
ours_t3 = sum(r["ours_rank"] != "" for r in rows)
base_t1 = sum(r["baseline_rank"] == 1 for r in rows)
base_t3 = sum(r["baseline_rank"] != "" for r in rows)

report = [
    "# Evaluation Report - ICMR Clinical KG Q&A\n",
    f"Clinical questions: **{N}** | Out-of-scope questions: **{len(OUT_OF_SCOPE)}**\n",
    "## Guideline retrieval accuracy\n",
    "| Method | Top-1 | Top-3 |", "|---|---|---|",
    f"| Baseline: keyword search only | {base_t1}/{N} ({pct(base_t1)}) | {base_t3}/{N} ({pct(base_t3)}) |",
    f"| **Ours: Gemini query understanding + graph search + LLM re-ranking** | **{ours_t1}/{N} ({pct(ours_t1)})** | **{ours_t3}/{N} ({pct(ours_t3)})** |\n",
    "## Safety\n",
    f"Out-of-scope questions correctly refused: **{refused}/{len(OUT_OF_SCOPE)}**\n",
]
if check_answers:
    ans = sum(r["answered"] for r in rows)
    cit = sum(r["cites_correct_stw"] for r in rows)
    report += ["## End-to-end answers\n",
               f"- Answered (not refused): **{ans}/{N}**",
               f"- Answer cites the correct STW: **{cit}/{N} ({pct(cit)})**\n"]
misses = [r for r in rows if r["ours_rank"] != 1]
if misses:
    report += ["## Misses (for error analysis)\n", "| Question | Expected | Got (top-1) |", "|---|---|---|"]
    report += [f"| {r['question']} | {r['expected']} | {r['ours_top1']} |" for r in misses]

with open("eval/report.md", "w", encoding="utf-8") as f:
    f.write("\n".join(report))
with open("eval/results.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys())
    w.writeheader()
    w.writerows(rows)

print("\n" + "\n".join(report))
print("\n📄 Saved: eval/report.md and eval/results.csv")