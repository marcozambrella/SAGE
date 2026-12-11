// Telecamere della casa: nome, stanza e cosa deve guardare ognuna (gli analizzatori del programma di casa, Marco
// 06/12). L'indirizzo non sta qui: si sceglie sul PC di casa, nella pagina che apre SAGE Home (D21, Marco 07/12).
import type { Analizzatore, TelecameraPrevista } from "../contratti";
import Campo from "../componenti/Campo";
import Icona from "../componenti/Icona";
import Pulsante from "../componenti/Pulsante";
import { nuovoId } from "../salvataggio";

// Cosa può guardare una telecamera, con il nome per la famiglia. "zona": la zona da disegnare sul PC di casa (pagina
// per collegare le telecamere, casa/collega.py, che ha la stessa tabella), senza la quale quell'analizzatore non vede
// niente.
const ANALIZZATORI: { nome: Analizzatore; titolo: string; zona: string }[] = [
  { nome: "caduta", titolo: "Falls", zona: "" },
  { nome: "inattivita", titolo: "Inactivity", zona: "" },
  { nome: "alzata_notturna", titolo: "Night-time rises", zona: "" },
  { nome: "agitazione", titolo: "Restless pacing", zona: "" },
  { nome: "bevuta", titolo: "Drinks", zona: "" },
  // niente zona del portapillole (Marco, 11/12): la pillola si riconosce dal gesto
  { nome: "farmaco", titolo: "Medications", zona: "" },
  { nome: "pasto", titolo: "Meals", zona: "table" },
  { nome: "sonno", titolo: "Time in bed", zona: "bed" },
  { nome: "uscita", titolo: "Leaving home", zona: "front door" },
  { nome: "bagno", titolo: "Bathroom visits", zona: "bathroom door" },
];

// Quelli che leggono solo le persone (la posa): costano poco e servono in ogni stanza.
const ANALIZZATORI_DI_BASE: Analizzatore[] = ["caduta", "inattivita", "alzata_notturna", "agitazione"];

type Proprieta = {
  valore: TelecameraPrevista[];
  onCambia: (nuove: TelecameraPrevista[]) => void;
};

export default function ModuloTelecamere({ valore, onCambia }: Proprieta) {
  function cambiaTelecamera(indice: number, nuova: TelecameraPrevista) {
    const copia = valore.slice();
    copia[indice] = nuova;
    onCambia(copia);
  }

  function togliTelecamera(indice: number) {
    const copia = valore.slice();
    copia.splice(indice, 1);
    onCambia(copia);
  }

  function aggiungiTelecamera() {
    const nuova: TelecameraPrevista = {
      id: nuovoId("telecamera"),
      nome: "",
      stanza: "",
      analizzatori: ANALIZZATORI_DI_BASE.slice(),
    };
    onCambia(valore.concat([nuova]));
  }

  // Accende o spegne un analizzatore della telecamera.
  function scambiaAnalizzatore(indice: number, nome: Analizzatore) {
    const telecamera = valore[indice];
    const nuovi: Analizzatore[] = [];
    for (const attivo of telecamera.analizzatori) {
      if (attivo !== nome) {
        nuovi.push(attivo);
      }
    }
    if (!telecamera.analizzatori.includes(nome)) {
      nuovi.push(nome);
    }
    cambiaTelecamera(indice, { ...telecamera, analizzatori: nuovi });
  }

  return (
    <div className="pila-larga">
      <p className="testo-secondario">
        Name each camera (or phone) and choose what it should watch. You connect them on the home computer with SAGE
        Home (the Cameras page shows how).
      </p>

      {valore.map((telecamera, indice) => (
        <div key={telecamera.id} className="riquadro pila">
          <div className="riga-spaziata">
            <span className="riga">
              <span className="bolla-icona">
                <Icona nome="telecamera" />
              </span>
              <h3>Camera {indice + 1}</h3>
            </span>
            <button
              type="button"
              className="pulsante pulsante-pericolo pulsante-icona"
              aria-label={"Remove camera " + (indice + 1)}
              onClick={() => togliTelecamera(indice)}
            >
              <Icona nome="cestino" />
            </button>
          </div>
          <div className="due-colonne">
            <Campo
              etichetta="Name"
              valore={telecamera.nome}
              onCambia={(testo) => cambiaTelecamera(indice, { ...telecamera, nome: testo })}
              segnaposto="e.g. Kitchen camera"
            />
            <Campo
              etichetta="Room"
              valore={telecamera.stanza}
              onCambia={(testo) => cambiaTelecamera(indice, { ...telecamera, stanza: testo })}
              segnaposto="e.g. Kitchen"
            />
          </div>
          <div className="pila" style={{ gap: 8 }}>
            <span className="campo-etichetta">What it watches</span>
            <div
              className="segmenti segmenti-a-capo"
              role="group"
              aria-label={"What camera " + (indice + 1) + " watches"}
            >
              {ANALIZZATORI.map((analizzatore) => (
                <button
                  key={analizzatore.nome}
                  type="button"
                  className="segmento"
                  aria-pressed={telecamera.analizzatori.includes(analizzatore.nome)}
                  onClick={() => scambiaAnalizzatore(indice, analizzatore.nome)}
                >
                  {analizzatore.titolo}
                </button>
              ))}
            </div>
            <ZoneDaDisegnare analizzatori={telecamera.analizzatori} />
          </div>
        </div>
      ))}

      <Pulsante variante="secondario" largo onClick={aggiungiTelecamera}>
        <Icona nome="piu" /> Add a camera
      </Pulsante>
    </div>
  );
}

// Le zone che servono agli analizzatori scelti: si disegnano sul PC di casa quando si collegano le telecamere.
function ZoneDaDisegnare({ analizzatori }: { analizzatori: Analizzatore[] }) {
  const zone: string[] = [];
  for (const analizzatore of ANALIZZATORI) {
    if (analizzatore.zona !== "" && analizzatori.includes(analizzatore.nome)) {
      zone.push(analizzatore.zona);
    }
  }
  if (zone.length === 0) {
    return null;
  }
  return (
    <p className="campo-aiuto">
      Draw the {zone.join(", ")} zone on the home computer when you connect the cameras with SAGE Home.
    </p>
  );
}
