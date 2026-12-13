import truststore
truststore.inject_into_ssl()

import os, sys, json, glob, time, re
from typing import List
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from google import genai
from google.genai import types, errors

load_dotenv()
client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
MODEL = os.getenv("GEMINI_MODEL")

IN_DIR = "data/extracted_text"
OUT_DIR = "data/extracted_json"
MAX_CHARS = 8000      # text sent to Gemini per call
SLEEP = 5             # pause between calls (free-tier friendly)
os.makedirs(OUT_DIR, exist_ok=True)

# ---------- Schema: what we want Gemini to extract ----------
class Drug(BaseModel):
    name: str
    dose: str = ""
    route: str = ""
    frequency: str = ""
    duration: str = ""
    indication: str = ""
    population: str = Field("", description="adult / child / neonate / pregnant etc.")

class Investigation(BaseModel):
    name: str
    purpose: str = ""
    care_level: str = Field("", description="primary / secondary / tertiary if stated")

class TreatmentStep(BaseModel):
    order: int
    action: str
    care_level: str = ""

class ChunkExtraction(BaseModel):
    disease_name: str
    specialty: str
    icd_codes: List[str] = []
    symptoms: List[str] = []
    signs: List[str] = []
    risk_factors: List[str] = []
    investigations: List[Investigation] = []
    drugs: List[Drug] = []
    treatment_steps: List[TreatmentStep] = []
    referral_criteria: List[str] = []
    red_flags: List[str] = []
    complications: List[str] = []
    differential_diagnoses: List[str] = []
    procedures: List[str] = []
    patient_advice: List[str] = []

PROMPT = """You are a clinical information extraction system.
Below is text from an official ICMR Standard Treatment Workflow (STW), file: {source}.
The text comes from a flowchart PDF, so lines may be broken or out of order.

Extract ONLY facts explicitly stated in the text. Do NOT add outside medical knowledge.
- Keep each item short (a few words), using the wording of the text.
- Drugs: capture dose, route, frequency, duration and population exactly as written.
- Treatment steps: keep the order of the workflow.
- If something is not present, return an empty list.

TEXT:
{text}
"""

# ---------- Split a document into chunks by page ----------
def make_chunks(full_text):
    pages = re.split(r"\n===== PAGE (\d+) =====\n", full_text)
    page_list = [(int(pages[i]), pages[i + 1]) for i in range(1, len(pages), 2)]
    chunks, cur_text, cur_pages = [], "", []
    for num, txt in page_list:
        if not txt.strip():
            continue
        if len(cur_text) + len(txt) > MAX_CHARS and cur_text:
            chunks.append((cur_pages, cur_text))
            cur_text, cur_pages = "", []
        # very long single page -> cut into pieces
        while len(txt) > MAX_CHARS:
            chunks.append(([num], txt[:MAX_CHARS]))
            txt = txt[MAX_CHARS:]
        cur_text += "\n" + txt
        cur_pages.append(num)
    if cur_text.strip():
        chunks.append((cur_pages, cur_text))
    return chunks

# ---------- Call Gemini with retries ----------
def extract(text, source):
    for attempt in range(10):
        try:
            resp = client.models.generate_content(
                model=MODEL,
                contents=PROMPT.format(source=source, text=text),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ChunkExtraction,
                    temperature=0,
                ),
            )
            return ChunkExtraction.model_validate_json(resp.text).model_dump()
        except errors.ClientError as e:
            if e.code == 429:
                wait = 60 * (attempt + 1)
                print(f"   ⏳ rate limit hit, waiting {wait}s...")
                time.sleep(wait)
            else:
                raise
        except errors.ServerError:
            print(f"   ⏳ server busy, waiting 30s... (attempt {attempt + 1}/10)")
            time.sleep(30)
        except Exception as e:
            err = e.__class__.__name__
            if err in ("ConnectError", "RemoteProtocolError", "ReadTimeout", "ConnectTimeout", "ReadError"):
                print(f"   🌐 network problem ({err}), waiting 30s... (attempt {attempt + 1}/10)")
                time.sleep(30)
            else:
                print(f"   ⚠️ bad output ({err}), retrying... (attempt {attempt + 1}/10)")
                time.sleep(5)
    return None

def count_items(ex):
    return sum(len(v) for v in ex.values() if isinstance(v, list))

# ---------- Main ----------
files = sorted(glob.glob(os.path.join(IN_DIR, "*.txt")))
if "--test" in sys.argv:
    files = [f for f in files if "asthma" in f]

print(f"Files to process: {len(files)}\n")
for n, path in enumerate(files, 1):
    name = os.path.basename(path).replace(".txt", "")
    out_path = os.path.join(OUT_DIR, name + ".json")
    if os.path.exists(out_path) and "--test" not in sys.argv:
        print(f"[{n}/{len(files)}] skip (done) {name}")
        continue

    with open(path, encoding="utf-8") as f:
        chunks = make_chunks(f.read())

    results, failed = [], False
    for pages, text in chunks:
        ex = extract(text, name + ".pdf")
        if ex is None:
            failed = True
            break
        results.append({"pages": pages, "text": text, "extraction": ex})
        time.sleep(SLEEP)

    if failed:
        print(f"\n⛔ Stopped at {name}. Check internet / quota (see messages above).")
        print("   Progress is saved - just rerun this script later (tomorrow).")
        sys.exit(1)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"source_pdf": name + ".pdf", "chunks": results}, f, indent=2, ensure_ascii=False)

    total = sum(count_items(r["extraction"]) for r in results)
    print(f"[{n}/{len(files)}] ✅ {name}: {len(chunks)} chunks, {total} items")

    if "--test" in sys.argv:
        ex = results[0]["extraction"]
        print("\n--- SAMPLE ---")
        print("Disease  :", ex["disease_name"], "|", ex["specialty"])
        for key in ["symptoms", "investigations", "drugs", "treatment_steps", "referral_criteria"]:
            print(f"{key:18}: {len(ex[key])} items")
        print("\nFirst 3 drugs:")
        for d in ex["drugs"][:3]:
            print("  ", d)