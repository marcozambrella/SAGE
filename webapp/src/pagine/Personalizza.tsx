// Personalizzazione guidata (D21, D28): cinque passi, poi si salva sul server della casa (Marco, 06/12) e si va a
// Cameras, dove si collega il programma di casa.
// Il portone di casa è solo annunciato (Marco, 25/11): il suo passo si salta. Niente passo dei contenitori
// (Marco, 03/12): bottiglia, bicchiere e tazza li riconoscono i modelli, con le loro capienze di base.
import { useState } from "react";
import { useNavigate } from "react-router";
import type { Personalizzazione } from "../contratti";
import Icona, { type NomeIcona } from "../componenti/Icona";
import Pulsante from "../componenti/Pulsante";
import ModuloAnziano from "../personalizzazione/ModuloAnziano";
import ModuloFarmaci from "../personalizzazione/ModuloFarmaci";
import ModuloPortone from "../personalizzazione/ModuloPortone";
import ModuloRegole from "../personalizzazione/ModuloRegole";
import ModuloTelecamere from "../personalizzazione/ModuloTelecamere";
import ModuloUnita from "../personalizzazione/ModuloUnita";
import { personalizzazioneVuota } from "../salvataggio";
import { ContestoUnita, unitaDelBrowser } from "../unita";

const PASSI = [
  { titolo: "Who are you looking after?", sotto: "A few details so SAGE can speak about them by name." },
  { titolo: "Medications", sotto: "SAGE checks each dose is taken, and on time." },
  { titolo: "Cameras", sotto: "Which rooms the cameras will watch." },
  { titolo: "Front door", sotto: "The one door that counts as going out." },
  { titolo: "Alerts and night hours", sotto: "When going out is a worry, and when night starts." },
];

type Proprieta = {
  // false se il server non l'ha salvata (il messaggio lo mostra App)
  onSalva: (personalizzazione: Personalizzazione) => Promise<boolean>;
};

export default function Personalizza({ onSalva }: Proprieta) {
  const [passo, setPasso] = useState(0);
  // L'unità parte dalla lingua del browser: chi ha il browser in inglese americano vede subito fl oz (Marco, 08/12).
  const [bozza, setBozza] = useState<Personalizzazione>({ ...personalizzazioneVuota(), unita: unitaDelBrowser() });
  const vai = useNavigate();

  const ultimoPasso = passo === PASSI.length - 1;
  const passoPortone = 3;
  const nomeMancante = bozza.anziano.nome.trim() === "";
  let nome = "them";
  if (!nomeMancante) {
    nome = bozza.anziano.nome.trim();
  }

  // Il pulsante principale; il portone si disegna poi sul PC di casa, quindi su quel passo è un semplice "Next".
  let testoAvanti = "Next";
  let iconaAvanti: NomeIcona = "freccia";
  if (ultimoPasso) {
    testoAvanti = "Save my home";
    iconaAvanti = "spunta";
  }

  // Un pallino per passo: pieno se fatto, gonfio e colorato se è quello attuale.
  const pallini = [];
  for (let indice = 0; indice < PASSI.length; indice++) {
    let classe = "passo";
    if (indice < passo) {
      classe = "passo passo-fatto";
    }
    if (indice === passo) {
      classe = "passo passo-attuale";
    }
    pallini.push(<span key={indice} className={classe} />);
  }

  async function avanti() {
    if (ultimoPasso) {
      const salvata = await onSalva(bozza);
      if (salvata) {
        vai("/cameras");
      }
      return;
    }
    setPasso(passo + 1);
    window.scrollTo(0, 0);
  }

  function indietro() {
    if (passo === 0) {
      vai("/");
      return;
    }
    setPasso(passo - 1);
    window.scrollTo(0, 0);
  }

  // I campi seguono l'unità della bozza: l'obiettivo d'acqua cambia appena la si sceglie.
  return (
    <ContestoUnita value={bozza.unita}>
      <div className="pagina-sola pila-larga">
        <div className="passi" aria-hidden="true">
          {pallini}
        </div>

        <div className="titolo-pagina" key={"titolo-" + passo}>
          <p className="testo-secondario testo-piccolo">
            Step {passo + 1} of {PASSI.length}
          </p>
          <h1>{PASSI[passo].titolo}</h1>
          <p className="testo-secondario">{PASSI[passo].sotto}</p>
        </div>

        <section className="scheda entrata-singola" key={"passo-" + passo}>
          {passo === 0 && (
            <div className="pila-larga">
              <ModuloAnziano valore={bozza.anziano} onCambia={(anziano) => setBozza({ ...bozza, anziano: anziano })} />
              <ModuloUnita valore={bozza.unita} onCambia={(unita) => setBozza({ ...bozza, unita: unita })} />
            </div>
          )}
          {passo === 1 && (
            <ModuloFarmaci valore={bozza.farmaci} onCambia={(farmaci) => setBozza({ ...bozza, farmaci: farmaci })} />
          )}
          {passo === 2 && (
            <ModuloTelecamere
              valore={bozza.telecamere}
              onCambia={(telecamere) => setBozza({ ...bozza, telecamere: telecamere })}
            />
          )}
          {passo === passoPortone && <ModuloPortone nomeAnziano={nome} />}
          {passo === 4 && (
            <ModuloRegole
              valore={bozza.regole}
              nomeAnziano={nome}
              onCambia={(regole) => setBozza({ ...bozza, regole: regole })}
            />
          )}
        </section>

        <div className="barra-azioni">
          <div className="barra-azioni-interno">
            <Pulsante variante="secondario" onClick={indietro}>
              <Icona nome="indietro" /> Back
            </Pulsante>
            <Pulsante disattivato={nomeMancante} onClick={avanti}>
              {testoAvanti} <Icona nome={iconaAvanti} />
            </Pulsante>
          </div>
        </div>
      </div>
    </ContestoUnita>
  );
}
