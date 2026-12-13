import truststore
truststore.inject_into_ssl()

import os, re, shutil, time, requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

PAGE = "https://www.icmr.gov.in/standard-treatment-workflows-stws"
OUT = "data/raw_pdfs"
MIN_FREE_GB = 1.5
headers = {"User-Agent": "Mozilla/5.0"}
os.makedirs(OUT, exist_ok=True)

# Files to skip: non-STW notices + combined "all"/volume files (duplicates)
SKIP_WORDS = ["shortlisting", "tppfor", "publicnotice", "saransh", "bsnl",
              "instructionsforpdf", "stw_manual", "stw_vol_", "cardiologyall"]
SKIP_EXACT = ["_ent.pdf", "_nephrology.pdf", "_endocrinology.pdf"]
ALL_PATTERN = re.compile(r"(^|[_\-])all([_\-.]|$)")   # matches _all / -all, not "gall"

def should_skip(name):
    n = name.lower()
    return (any(w in n for w in SKIP_WORDS)
            or any(n.endswith(e) for e in SKIP_EXACT)
            or ALL_PATTERN.search(n.split("_", 1)[-1]) is not None)

def free_gb():
    return shutil.disk_usage(OUT).free / (1024 ** 3)

soup = BeautifulSoup(requests.get(PAGE, headers=headers, timeout=60).text, "html.parser")
links = []
for a in soup.find_all("a", href=True):
    url = urljoin(PAGE, a["href"])
    if url.lower().endswith(".pdf") and url not in links:
        links.append(url)

todo = [u for u in links if not should_skip(u.split("/")[-1])]
print(f"Found {len(links)} PDFs -> downloading {len(todo)} single-disease STWs")
print(f"Free space now: {free_gb():.1f} GB\n")

done, total_mb = 0, 0
for i, url in enumerate(todo, 1):
    name = url.split("/")[-1]
    path = os.path.join(OUT, name)

    if os.path.exists(path) and os.path.getsize(path) > 0:
        print(f"[{i}/{len(todo)}] already have {name}")
        done += 1
        continue

    if free_gb() < MIN_FREE_GB:
        print(f"\n⛔ Stopped: less than {MIN_FREE_GB} GB free. Free up space and rerun.")
        break

    for attempt in range(3):
        try:
            r = requests.get(url, headers=headers, timeout=180)
            r.raise_for_status()
            with open(path, "wb") as f:
                f.write(r.content)
            mb = len(r.content) / (1024 * 1024)
            total_mb += mb
            done += 1
            print(f"[{i}/{len(todo)}] {mb:6.1f} MB  {name}")
            break
        except Exception as e:
            print(f"   retry {attempt+1} for {name}: {e}")
            time.sleep(3)

print(f"\n✅ Done: {done}/{len(todo)} files, {total_mb:.0f} MB downloaded this run")
print(f"Free space left: {free_gb():.1f} GB")