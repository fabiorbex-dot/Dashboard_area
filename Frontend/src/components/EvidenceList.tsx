import type { Evidence } from "../api/types";

type Props = {
  evidence: Evidence[];
  busyId: string | null;
  onToggle: (id: string, active: boolean) => void;
};

export function EvidenceList({ evidence, busyId, onToggle }: Props) {
  if (!evidence.length) {
    return (
      <p className="note">
        Nessuna evidenza per questo job (o job non ancora completato). Avvia
        l&apos;analisi dalla colonna sinistra.
      </p>
    );
  }
  return (
    <div id="als">
      {evidence.map((ev) => (
        <div key={ev.id} className={`al${ev.active ? "" : " inactive"}`}>
          <div>
            <b>
              {ev.module} · {ev.summary}
            </b>
            <small>
              lon {ev.lon.toFixed(3)}, lat {ev.lat.toFixed(3)}
            </small>
          </div>
          <div className="al-actions">
            <span className={`lv ${ev.level}`}>{ev.level}</span>
            <button
              type="button"
              className="chip"
              disabled={busyId === ev.id}
              onClick={() => onToggle(ev.id, !ev.active)}
            >
              {ev.active ? "ON" : "OFF"}
            </button>
          </div>
        </div>
      ))}
      <p className="note" style={{ marginTop: 8 }}>
        Cerchio rosso sulla mappa = zona in cui l&apos;indice satellitare converge
        con la condizione meteo. Indicatore di screening, non certificazione.
      </p>
    </div>
  );
}
