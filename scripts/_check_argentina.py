import sys, os, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx, re

BRACKET_RE = re.compile(
    r'\bbetween\b'
    r'|\b\d+(\.\d+)?\s*%\s*(and|to|–|-)\s*\d',
    re.IGNORECASE,
)

# token_ids de nuestra DB
token_ids = {
    "Peru":     "4999738999570882868980590148352846205066876905755920761575786200158980011107",
    "Bulgaria": "113943775143639643501196325916610418795807200858709344542160621720158600944822",
    "Viking":   "76192220387688856530331724893194500412000598209168681188573909368253498367853",
    "?1 0.23":  "56554523060644568471582974915044554477116117928916709469160690941877038116233",
    "Heat NO":  "25910066682251421075284936345910404466345137885479420345823778681471185145877",
    "?2 0.23":  "48330259967430438453333733278772415760012740650853887104577138951826512864667",
}

async def main():
    async with httpx.AsyncClient(timeout=15.0) as c:
        for label, tid in token_ids.items():
            r = await c.get(
                "https://gamma-api.polymarket.com/markets",
                params={"clob_token_ids": tid},
            )
            data = r.json()
            markets = data if isinstance(data, list) else data.get("markets", data.get("data", []))
            if markets:
                q = markets[0].get("question", "N/A")
                bracket = "BRACKET ⚠️" if BRACKET_RE.search(q) else "normal"
                print(f"[{label}] [{bracket}] {q[:80]}")
            else:
                # fallback: buscar por clobTokenIds
                r2 = await c.get(
                    "https://gamma-api.polymarket.com/markets",
                    params={"clobTokenIds": tid},
                )
                data2 = r2.json()
                markets2 = data2 if isinstance(data2, list) else data2.get("markets", data2.get("data", []))
                if markets2:
                    q = markets2[0].get("question", "N/A")
                    bracket = "BRACKET ⚠️" if BRACKET_RE.search(q) else "normal"
                    print(f"[{label}] [{bracket}] {q[:80]}")
                else:
                    print(f"[{label}] NOT FOUND en Gamma")

asyncio.run(main())
