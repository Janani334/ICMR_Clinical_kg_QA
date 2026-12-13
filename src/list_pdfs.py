import truststore
truststore.inject_into_ssl()   # same certificate fix

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

PAGE = "https://www.icmr.gov.in/standard-treatment-workflows-stws"
headers = {"User-Agent": "Mozilla/5.0"}

html = requests.get(PAGE, headers=headers, timeout=60).text
soup = BeautifulSoup(html, "html.parser")

# Collect every PDF link (remove duplicates)
links = []
for a in soup.find_all("a", href=True):
    url = urljoin(PAGE, a["href"])
    if url.lower().endswith(".pdf") and url not in links:
        links.append(url)

print(f"Found {len(links)} unique PDFs\n")

total_mb = 0
for i, url in enumerate(links, 1):
    try:
        r = requests.head(url, headers=headers, timeout=30, allow_redirects=True)
        mb = int(r.headers.get("Content-Length", 0)) / (1024 * 1024)
    except Exception:
        mb = 0
    total_mb += mb
    print(f"{i:3}. {mb:6.1f} MB  {url.split('/')[-1]}")

print(f"\nTOTAL: {total_mb:.0f} MB")
