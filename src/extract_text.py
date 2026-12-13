import os, glob
import pymupdf  # PyMuPDF

IN_DIR = "data/raw_pdfs"
OUT_DIR = "data/extracted_text"
os.makedirs(OUT_DIR, exist_ok=True)

good, low_text, broken = [], [], []

pdfs = sorted(glob.glob(os.path.join(IN_DIR, "*.pdf")))
print(f"Processing {len(pdfs)} PDFs...\n")

for path in pdfs:
    name = os.path.basename(path).replace(".pdf", "")
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        broken.append(name)
        print(f"❌ BROKEN  {name}: {e}")
        continue

    parts, total_chars = [], 0
    for page_no, page in enumerate(doc, 1):
        text = page.get_text("text").strip()
        total_chars += len(text)
        parts.append(f"\n===== PAGE {page_no} =====\n{text}")
    doc.close()

    with open(os.path.join(OUT_DIR, name + ".txt"), "w", encoding="utf-8") as f:
        f.write("".join(parts))

    avg = total_chars / max(len(parts), 1)
    if avg < 200:        # very little text per page → probably an image PDF
        low_text.append(name)
        print(f"⚠️  LOW TEXT {name}  ({len(parts)} pages, {avg:.0f} chars/page)")
    else:
        good.append(name)

print("\n========== SUMMARY ==========")
print(f"✅ Good text PDFs : {len(good)}")
print(f"⚠️  Low-text PDFs  : {len(low_text)}  (need OCR later)")
print(f"❌ Broken PDFs    : {len(broken)}")