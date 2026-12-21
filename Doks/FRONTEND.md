# Frontend (Prodotto / UX)

## Avvio

```powershell
# Terminal 1 — API (con PYTHONPATH e .env)
uvicorn app.main:app --app-dir Backend --reload --host 127.0.0.1 --port 8000

# Terminal 2 — Worker
.\Scripts\run_worker.ps1

# Terminal 3 — UI
cd Frontend
npm install
npm run dev
```

UI: `http://127.0.0.1:5173` (proxy `/api` → backend).

## Funzioni

- Login JWT (token in `sessionStorage`)
- Selezione AOI ISTAT (Nardò / Lecce / Gallipoli)
- Selezione moduli analitici
- Avvio job + polling stato
- Mappa OSM + marker evidenze
- Accendi/spegni evidenze (PATCH API)
- Download PDF (link firmato)

## Limiti UX (onesti)

- Disegno poligono libero non ancora in UI (c’è in bozza HTML)
- Layer satellitari/raster non migrati dal monolite HTML
- Grafici meteo storici non in UI (solo KPI contesto)
- Dipende da API+worker attivi in locale
