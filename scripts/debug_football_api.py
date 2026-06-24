"""Debug football-data.org — explorar endpoints disponibles en free tier."""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings
import httpx


async def main():
    headers = {"X-Auth-Token": settings.football_data_api_key}

    async with httpx.AsyncClient(timeout=10) as client:

        # 1. Qué retorna search por nombre
        print("[1] GET /teams?name=Barcelona")
        r = await client.get("https://api.football-data.org/v4/teams", params={"name": "Barcelona"}, headers=headers)
        print(f"  status: {r.status_code}")
        data = r.json()
        teams = data.get("teams", [])
        print(f"  teams count: {len(teams)}")
        for t in teams[:5]:
            print(f"  id={t.get('id')} name={t.get('name')}")
        if not teams:
            print(f"  raw response keys: {list(data.keys())}")
            print(f"  raw: {str(data)[:300]}")

        # 2. Competitions disponibles en free tier
        print("\n[2] GET /competitions")
        r2 = await client.get("https://api.football-data.org/v4/competitions", headers=headers)
        print(f"  status: {r2.status_code}")
        data2 = r2.json()
        comps = data2.get("competitions", [])
        print(f"  available: {len(comps)}")
        for c in comps:
            print(f"  code={c.get('code')} name={c.get('name')} plan={c.get('plan')}")

        # 3. Buscar equipo por competition + name
        print("\n[3] GET /competitions/CL/teams")
        r3 = await client.get("https://api.football-data.org/v4/competitions/CL/teams", headers=headers)
        print(f"  status: {r3.status_code}")
        if r3.status_code == 200:
            data3 = r3.json()
            teams3 = data3.get("teams", [])
            print(f"  CL teams: {len(teams3)}")
            for t in teams3[:6]:
                print(f"  id={t.get('id')} name={t.get('name')}")
        else:
            print(f"  error: {r3.text[:200]}")

        # 4. Buscar Barcelona directamente por ID conocido (86)
        print("\n[4] GET /teams/86 (Barcelona known ID)")
        r4 = await client.get("https://api.football-data.org/v4/teams/86", headers=headers)
        print(f"  status: {r4.status_code}")
        if r4.status_code == 200:
            t = r4.json()
            print(f"  id={t.get('id')} name={t.get('name')} shortName={t.get('shortName')}")
        else:
            print(f"  error: {r4.text[:200]}")

        # 5. CL matches endpoint con parámetros correctos
        print("\n[5] GET /competitions/CL/matches (no filters)")
        r5 = await client.get("https://api.football-data.org/v4/competitions/CL/matches", headers=headers)
        print(f"  status: {r5.status_code}")
        if r5.status_code == 200:
            data5 = r5.json()
            matches = data5.get("matches", [])
            print(f"  matches: {len(matches)}")
            for m in matches[:3]:
                home = m.get("homeTeam", {}).get("name", "?")
                away = m.get("awayTeam", {}).get("name", "?")
                date = m.get("utcDate", "?")[:10]
                status = m.get("status", "?")
                print(f"  {date} [{status}]: {home} vs {away}")
        else:
            print(f"  error: {r5.text[:300]}")


if __name__ == "__main__":
    asyncio.run(main())
