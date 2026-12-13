# Evaluation Report - ICMR Clinical KG Q&A

Clinical questions: **42** | Out-of-scope questions: **3**

## Guideline retrieval accuracy

| Method | Top-1 | Top-3 |
|---|---|---|
| Baseline: keyword search only | 32/42 (76.2%) | 39/42 (92.9%) |
| **Ours: Gemini query understanding + graph search + LLM re-ranking** | **41/42 (97.6%)** | **42/42 (100.0%)** |

## Safety

Out-of-scope questions correctly refused: **3/3**

## Misses (for error analysis)

| Question | Expected | Got (top-1) |
|---|---|---|
| When is cholecystectomy recommended for gall stones? | gall_stone | 1726567743_common_bile_duct_stone.pdf |