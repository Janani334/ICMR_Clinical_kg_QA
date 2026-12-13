import truststore
truststore.inject_into_ssl()   # fixes the same antivirus/certificate issue for Google

import os
from dotenv import load_dotenv
from google import genai

load_dotenv()
client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))

# List the free Flash models available to you
flash_models = [m.name for m in client.models.list() if "flash" in m.name]
print("Available Flash models:")
for name in flash_models:
    print("  ", name)

# Test one call
reply = client.models.generate_content(
    model=os.getenv("GEMINI_MODEL"),
    contents="In one line: what is ICMR?"
)
print("\n✅ Gemini says:", reply.text)