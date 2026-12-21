## Architettura (step 1)

Scaffold SAAS con baseline di sicurezza e SAST. Documentazione in `Doks/`:

- `Doks/ARCHITECTURE.md` — componenti, confini di fiducia, flussi
- `Doks/THREAT_MODEL.md` — minacce STRIDE e mitigações
- `Doks/SECURITY.md` — controlli SAST/SCA e checklist
- `Doks/LOGGING.md` / `Doks/SECRETS.md` — log strutturati e gestione secrets
- `Doks/CONNECTORS.md` — Open-Meteo, Planetary Computer (EO/DEM)
- `Doks/REPORT_PDF.md` — report PDF firmato / download
- `Doks/ENGINE.md` — motore analitico / moduli / soglie
- `Doks/FRONTEND.md` — UI React (login, mappa, PDF)
- `Doks/PLATFORM.md` — compose, quota, readiness, backup
- `Doks/QUALITY.md` / `Doks/GO_LIVE.md` — SAST, smoke, checklist cutover
- `Doks/END_OF_PROJECT_REVIEW.md` — **limiti restanti (onesti)** di chiusura

Avvio controlli locali: `Scripts/run_sast_local.ps1`  
Smoke go-live: `Scripts/smoke_api.ps1` (API+worker già su)  
Config di esempio: `.env.example` → copiare in `.env`  
Migrazioni DB: `Scripts/migrate.ps1` · Worker: `Scripts/run_worker.ps1`  
Frontend: `Scripts/run_frontend.ps1`

---

	Cosa si deve ottenere (risultato che ci si aspetta):
un SAAS "modulare" (intendo un prodotto che funzioni con una o più opzioni che vengono elaborate incrociando i dati, in base all'esigenza di 
chi utilizzerà il software) e "predittivo" (intendo che tramite l'incrocio dei dati sia in grado di indicare punti da portare all'attenzione sulla
mappa su cui si debba approfindire un'indagine) che una volta avviato dia la possibilità di indicare un'area di interesse (comune, provincia,
regione, nazione) e su questo ritaglio faccia convergere i dati da fonti attendibili, incrociando il valore degli indici utilizzati per 
l'osservazione della terra con la morfologia del territorio selezionato, le previsioni meteo e lo storico degli indici e del meteo, per restituire
un punto di attenzionamento predittivo sull'area con un'evidenza interattiva che restituisce una descrizione sintetica al passaggio del mouse, 
e che possa essere "accesa" o "spenta", ma non eliminata.
	Output del SAAS derivante dai match tra indici, meteo, morfologia, storico:
Output del software, un documento di report (scaricabile in PDF) che risponde alle esigenze dell'utente integrando mappe, evidenze, layers delle mappe,
tabelle e grafici con valori estrapolati dall'area e dagli indici incrociati di riferimento, da generare al momento della richiesta.
le interazioni tra indici, meteo, morfologia e storico, nell'area di interesse, devono restituire un punto di attenzione che non è un alert inteso 
come pericolo estremo imminente, ma come un punto del territorio che viene portato all'attenzione, o messo in evidenza, data la convergenza dei 
valori di indici, meteo, morfologia e storico. La possibilità, inoltre, di generare un vero e proprio report, scaricabile in pdf, di un'area
selezionata tramite poligono, oppure dell'intera zona visualizzata dal viewer, che riporta mappe, layers, descrizioni dei valori, tabelle e grafici.
Nel percorso "C:\Workspace\Dashboard Area Comunale\dashboard_territorio_nardo_Q.html" ho salvato l'ultima versione in HTML come bozza del progetto.
	Le fonti più attendibili da cui si deve attingere per i dati sono:
- Planetary Computer                   --  Immagini degli indici (utilizzare le scene che risultano più efficaci per lo scopo del software)
- European Ground Motion Service EGMS  --  Indice: SAR o inSAR, elaborazione radar e punti di spostamento cumulato del suolo con palette jet invertita
                                           e monitoraggio erosione costiera
- Copernicus Browser                   --  Indici: NDVI clorofilla stato della vegetazione; NDWI accumuli d'acqua; FRP e FWI(hotspot) incendi in corso;
										   NBR area incendiata; NCDI torbidità dell'acqua marina.
- Tinitaly INGV DEM                    --  Curve di livello (isoipse), altimetria del suolo (morfologia) Digital Elevation Model
- Open Meteo                           --  previsioni meteo e moto ondoso da incrociare con gli indici
- Open Street                          --  Carta stradale
- ISTAT                                --  Limiti comunali, provinciali, regionali per il ritaglio delle scene satellitari sull'area selezionata
	Cosa deve essere scaricato e aggiornato e cosa va in "local storage" o "cache" per tenere traccia dello storico:
nello specifico, dalle fonti si deve ottenere:
- scena satellitare negli indici di riferimento SAR, NDVI, NDWI, FRP e FWI, NBR, NCDI, (SAR 1 volta ogni 6 mesi o ogni anno; NDVI più in 
primavera / estate e meno in autunno / inverno; NDWI più in autunno / inverno e meno in primavera / estate; NCDI clorofilla nelle acque marine 
settimanale o mensile FRP e FWI(hotspot) indice degli incendi attivi e aree incendiate, da Giugno a Settembre (?) giornalmente; NRB storico)
- area comunale, regionale o nazionale da specificare al primo avvio
- previsioni meteo (e storico di un anno per il confronto) 
- digital, surface, modello DEM
- curve di livello o isoipse, DEM, area ritagliata su comune, regione non cambiano nel tempo e non necessitano di storico o aggiornamenti.
Timing di chiamata alle fonti da calibrare ai fini di un output il più possibile attendibile e completo da parte del software.
	Come gli indici devono interagire col meteo, la morfologia, lo storico:
- SAR deve partire già con uno storico delle scene distanti mesi o uno o due anni nel tempo per partire con un delta con la scena più aggiornata
e su questo restituire i punti di spostamento (se la fonte restituisce già i punti di spostamento già elaborati, procedere con il salvataggio delle
scene per iniziaare a creare uno storico) e presenza di forti piogge.
- NDVI dallo storico delta con scena aggiornata, evoluzione della vegetazione nel territorio selezionato tramite delta.
- NDWI tramite storico (scene precedenti autunno / inverno / primavera ?) indice dell'acqua, la probabilità di pioggia nell'area, e lettura del 
DEM e curve di livello, deve indicare i punti di accumulo e deflusso dell'acqua.
- NBR dell'area incendiata, storico delle scene precedenti.
- FRP e FWI(hotspot) quando e dove NDVI riporta un livello estremamente basso di clorofilla, (scene precedenti probabilmente primavera / estate 
passata) vento con forte intensità e direzione, temperatura alta (sopra i 33°C ?), sole o nuvole, ma non in presenza di previsoione pioggia
(assenza di pioggia e indice della clorofilla estremamente basso possono indicare probabilià di incendio).
- SAR erosione costiera storico degli anni precedenti e delta con la scena più aggiornata disponibile.
- NCDI clorofilla nelle acque marine storico degli anni precedenti e delta con la scena più aggiornata disponibile.