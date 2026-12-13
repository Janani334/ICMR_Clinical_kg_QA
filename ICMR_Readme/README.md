# ICMR Clinical Guideline Assistant
### A Knowledge-Graph based Clinical Q&A system built on official ICMR Standard Treatment Workflows
 
**Live demo:** https://icmr-clinical-assistant.streamlit.app
 
I built this project to answer one question well: *"Can a doctor ask a clinical question in plain language and get the correct answer from the correct official guideline, with proof of where it came from?"*
 
The system reads **161 official ICMR Standard Treatment Workflows (STWs)**, turns them into a **Neo4j knowledge graph of 22,758 nodes**, and uses an AI agent to find the right guideline for each question and answer **only from that guideline, with citations**.
 
> **Note:** This is a learning project for clinical decision support. It is not a replacement for clinical judgement. Always verify with the full ICMR STW.
 

![System Architecture](../Architecture_img/architecture.png)
 

---
 
## Key results
 
| What was required | What I achieved |
|---|---|
| More than 14,000 nodes in the graph | **22,758 nodes** and **56,902 relationships** |
| Fetch the correct guideline for the question | **97.6% correct at rank 1**, **100% within the top 3** (42 test questions) |
| Use official ICMR guidelines | **161 STW PDFs** downloaded from icmr.gov.in |
| Safe answers | Every statement is **cited** to the STW page, and off-topic questions are **refused** (3/3) |
 
---
 
## Why a knowledge graph?
 
A normal chatbot answers from memory, so it can invent a dose. I wanted the opposite:
 
- **Facts come only from the ICMR guidelines.** Nothing else is stored in the database.
- **Facts are connected.** For example, *Dengue → refer if → bleeding*, or *Asthma → treated with → Budesonide 100 µg BD*.
- **Every fact remembers its source** (PDF and page), so every answer can be checked.
- **If no guideline matches, the system says so** instead of guessing.
 
---
 
## How it works
 
The project has two parts.
 
### Part 1: Build the knowledge graph (done once)
 
1. **Download** the 161 single-disease STW PDFs from the ICMR website.
2. **Extract text** from each PDF with PyMuPDF.
3. **Extract medical facts with AI.** Gemini reads each guideline and returns structured data (checked with a Pydantic schema): disease, symptoms, signs, investigations, drugs with dose/route/frequency, treatment steps in order, referral criteria, red flags and patient advice.
4. **Load into Neo4j.** Shared concepts (for example one *Paracetamol* node) are merged across diseases, while disease-specific facts (for example a dose for one condition) get their own node.
5. **Add a statement layer.** Every meaningful line of each guideline becomes a node linked to the medical terms it mentions. This allows line-level evidence for answers.
 
### Part 2: Answer a question (LangGraph agent)
 
| Step | What happens | Example |
|---|---|---|
| 1. Understand | Gemini converts the question into clinical terms, intent and patient group | *"newborn having fits"* → neonatal seizures, treatment, neonate |
| 2. Retrieve | Neo4j full-text search scores every guideline (disease name + guideline lines, UK/US spellings, adult/child weighting) | Top 5 candidate STWs |
| 3. Refuse (if needed) | If nothing scores high enough, the system answers *"not covered by ICMR STWs"* | *"What is the capital of France?"* |
| 4. Re-rank | Gemini picks the best guideline from the top 5 | Neonatal Seizures STW |
| 5. Build context | Cypher queries pull the relevant facts: doses, ordered steps, referral criteria, red flags and the exact lines, each with its PDF and page | 30–60 facts |
| 6. Answer | Gemini writes the answer **only from those facts** and cites every statement like [1] | Answer + sources |
 
The app also supports **follow-up questions** (for example *"what about adults?"*) and keeps a **chat history** of past conversations.
 
---
 
## Knowledge graph design
 
```
(Specialty) <-BELONGS_TO- (Disease) -HAS_SYMPTOM-> (Symptom)
                             |-HAS_SIGN-> (Sign)
                             |-HAS_RISK_FACTOR-> (RiskFactor)
                             |-DIAGNOSED_BY-> (Investigation) -AVAILABLE_AT-> (CareLevel)
                             |-TREATED_WITH-> (DrugRegimen) -USES_DRUG-> (Drug)
                             |-HAS_STEP-> (TreatmentStep) -NEXT_STEP-> (TreatmentStep)
                             |-REFER_IF-> (ReferralCriterion)
                             |-HAS_RED_FLAG-> (RedFlag)
                             |-HAS_COMPLICATION-> (Complication)
                             |-DIFFERENTIAL_DIAGNOSIS-> (Disease)
                             |-HAS_ICD-> (ICDCode)
 
(Document) -HAS_CHUNK-> (Chunk) -ABOUT-> (Disease)
(Chunk) -HAS_STATEMENT-> (Statement) -MENTIONS-> (Drug / Symptom / Investigation / ...)
```
 
| Node type | Count | Node type | Count |
|---|---:|---|---:|
| Statement | 12,718 | Disease | 509 |
| DrugRegimen | 1,178 | RiskFactor | 508 |
| TreatmentStep | 1,061 | Procedure | 481 |
| Sign | 1,023 | Complication | 411 |
| Investigation | 1,016 | Chunk | 205 |
| Symptom | 836 | ICDCode | 173 |
| RedFlag | 684 | Document | 161 |
| Drug | 650 | Specialty | 65 |
| ReferralCriterion | 544 | CareLevel | 3 |
| PatientAdvice | 532 | **Total** | **22,758** |
 
**Why the `Statement` nodes?** They form a *lexical graph*: each guideline line is linked to the entities it mentions. This gives line-level provenance, so an answer can be traced to the exact text in the STW.
 
---
 
## Evaluation
 
I tested retrieval with **42 clinical questions** across 30+ specialties (doctor-style and everyday wording), each labelled with the STW that should answer it, plus **3 off-topic questions**.
 
| Method | Correct at rank 1 | Correct in top 3 |
|---|---|---|
| Keyword search only (baseline) | 32/42 (76.2%) | 39/42 (92.9%) |
| **My system** (question understanding + graph search + LLM re-ranking) | **41/42 (97.6%)** | **42/42 (100%)** |
 
- Off-topic questions refused: **3/3**
- Typical answer time: **about 5 seconds**
 
**What improved accuracy, step by step:**
1. Gemini question understanding (everyday words → clinical terms)
2. UK/US spelling handling (*haemorrhage / hemorrhage*), since ICMR uses UK spelling
3. Adult vs child weighting of guidelines
4. LLM re-ranking of the top 5 candidates
 
**Remaining miss:** *"When is cholecystectomy recommended for gall stones?"* ranked *Common Bile Duct Stone* first (the correct *Gall Stone Disease* STW was second). Both guidelines cover very similar topics.
 
Full results: `eval/report.md` and `eval/results.csv`.
 
---
 
## Example
 
**Question:** *When should a child with dengue be referred?*
 
**Guideline found:** Dengue Fever (ICMR STW)
 
**Answer (shortened):**
- Cold extremities and restlessness [1]
- Acute abdominal pain [1]
- Decreased urine output [1]
- Bleeding and haemoconcentration [1]
- In case of shock, start a bolus and arrange urgent referral to a facility with a PICU [1]
 
**Source:** [1] `1725952338_paediatrics_dengue_fever.pdf`, page 1
 
---
 
## Tech stack
 
| Area | Tools |
|---|---|
| Language | Python |
| PDF and web | PyMuPDF, Requests, BeautifulSoup |
| AI model | Google Gemini API (Flash-Lite), Pydantic structured output |
| Graph database | Neo4j AuraDB, Cypher, full-text (Lucene) indexes |
| Agent | LangGraph, LangChain |
| Web app and hosting | Streamlit, Streamlit Community Cloud, GitHub |
 
All tools used are free.
 
---
 
## Project structure
 
```
├── src/
│   ├── list_pdfs.py          # finds all STW PDFs on the ICMR website
│   ├── download_pdfs.py      # downloads the 161 single-disease STWs
│   ├── extract_text.py       # PDF → text, with a quality check
│   ├── extract_entities.py   # Gemini extracts structured medical facts
│   ├── load_graph.py         # builds the knowledge graph in Neo4j
│   ├── add_statements.py     # adds the line-level Statement layer
│   ├── retriever.py          # question understanding, search, re-ranking
│   ├── qa_pipeline.py        # LangGraph agent that produces cited answers
│   ├── app.py                # Streamlit web app with chat history
│   ├── evaluate.py           # accuracy test against a keyword baseline
│   └── test_setup.py, test_gemini.py   # connection checks
├── data/
│   ├── extracted_text/       # text of each STW
│   └── extracted_json/       # structured facts extracted from each STW
├── eval/                     # evaluation report and results
├── .streamlit/config.toml    # app theme and settings
└── requirements.txt
```
 
---
 
## Run it yourself
 
**1. Install**
```bash
python -m venv venv
venv\Scripts\activate          # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
```
 
**2. Create a `.env` file** in the project folder with your own keys:
```
NEO4J_URI=neo4j+s://<your-instance>.databases.neo4j.io
NEO4J_USERNAME=<your-username>
NEO4J_PASSWORD=<your-password>
GOOGLE_API_KEY=<your-gemini-api-key>
GEMINI_MODEL=gemini-3.5-flash-lite
```
A free Neo4j database is available at console.neo4j.io and a free Gemini key at aistudio.google.com.
 
**3. Build the graph.** The extracted facts are already in `data/extracted_json`, so there is no need to run the slow AI extraction again:
```bash
python src/load_graph.py
python src/add_statements.py
python src/retriever.py        # creates search indexes and runs a quick test
```
 
**4. Start the app**
```bash
streamlit run src/app.py
```
 
**Optional:** to rebuild everything from the original PDFs, run `download_pdfs.py`, `extract_text.py` and `extract_entities.py` first. To check accuracy, run `evaluate.py`.
 
---
 
## Limitations
 
- STWs are **flowchart-style PDFs**, so some layout meaning (arrows and branches) is lost when converted to text.
- Facts were **extracted by AI** and spot-checked against the PDFs, but **not reviewed by a clinician**.
- Similar terms are not yet merged (for example *paracetamol* and *acetaminophen*), and specialty labels have some variants.
- The evaluation set is small (42 questions) and written by me.
- The demo runs on free plans, so it may pause after inactivity or reach the daily AI request limit.
 
## Future improvements
 
- Synonym and ontology mapping (SNOMED CT, ICD-10, standard drug names)
- Hybrid search with vector embeddings on guideline lines
- Clinician-reviewed test questions and answer-faithfulness scoring
- More ICMR guideline documents beyond the STWs
- Support for Indian languages (Hindi, Tamil)
 
---
 

 