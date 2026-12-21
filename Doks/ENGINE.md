# Motore analitico

## Componenti

| Pezzo | Ruolo |
|-------|--------|
| `hydrology.py` | Priority-flood + accumulo D8 + `dem_pits` su griglia DEM preview |
| `thresholds.py` | Soglie di screening (`status=hypothesis`) |
| `modules.py` | Moduli accendibili dall’AOI (`modules: [...]`) |
| `fusion.py` | Incrocio contesto → evidenze con id stabile |
| `evidence` service + tabella | Persistenza; **on/off**, mai delete API |

## Moduli

`GET /api/v1/analysis/modules` — catalogo.

Esempio AOI: `"modules": ["fire", "ndwi", "dem"]`.

## Evidenze

- `GET .../jobs/{id}/evidence`
- `PATCH .../jobs/{id}/evidence/{stable_id}` body `{"active": false}`
- Nessun endpoint DELETE

## Validazione scientifica

Le soglie in `thresholds.py` sono **ipotesi** allineate alla bozza HTML.  
Devono essere riviste con dominio (enti / esperti) prima di usi decisionali.
