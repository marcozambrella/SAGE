// Settings: la stessa personalizzazione della procedura guidata, modificabile dopo (D21), salvata sul server della
// casa (Marco, 06/12). Più la famiglia (codice di invito e chi c'è) e l'account (uscire, cancellarlo).
import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { Casa, Personalizzazione, Unita } from "../contratti";
import { leggiCasa, messaggioErrore, nuovoCodiceInvito } from "../api";
import { ContestoUnita, useUnita } from "../unita";
import Icona from "../componenti/Icona";
import Pulsante from "../componenti/Pulsante";
import Scheda from "../componenti/Scheda";
import TitoloPagina from "../componenti/TitoloPagina";
import ModuloAnziano from "../personalizzazione/ModuloAnziano";
import ModuloFarmaci from "../personalizzazione/ModuloFarmaci";
import ModuloPortone from "../personalizzazione/ModuloPortone";
import ModuloRegole from "../personalizzazione/ModuloRegole";
import ModuloTelecamere from "../personalizzazione/ModuloTelecamere";
import ModuloUnita from "../personalizzazione/ModuloUnita";
import ScorciatoiaZone from "../componenti/ScorciatoiaZone";

type Proprieta = {
  demo: boolean;
  personalizzazione: Personalizzazione | null;
  // Solo per la casa demo: l'unità scelta resta in questo browser (unita.ts).
  onCambiaUnitaDemo: (unita: Unita) => void;
  onSalva: (personalizzazione: Personalizzazione) => void;
  onEsci: () => void;
  onCancellaAccount: () => void;
};

export default function Impostazioni(proprieta: Proprieta) {
  const { demo, personalizzazione, onCambiaUnitaDemo, onSalva, onEsci, onCancellaAccount } = proprieta;
  const unita = useUnita();
  if (demo || personalizzazione === null) {
    return (
      <div className="pila-larga entrata pagina-stretta">
        <TitoloPagina titolo="Settings" />
        <Scheda titolo="Units" icona="goccia">
          <div className="pila">
            <ModuloUnita valore={unita} onCambia={onCambiaUnitaDemo} />
            <p className="campo-aiuto">In the demo home this choice stays in this browser.</p>
          </div>
        </Scheda>
        <Scheda titolo="The demo home can't be changed" icona="casa">
          <div className="pila">
            <p className="testo-secondario">
              Its medications, cameras and alert hours come from the recorded demo. Your own settings are saved in your
              home's account.
            </p>
            <Link to="/settings" className="pulsante pulsante-secondario">
              Open my settings <Icona nome="freccia" />
            </Link>
          </div>
        </Scheda>
      </div>
    );
  }
  return (
    <ImpostazioniCasaCliente
      personalizzazione={personalizzazione}
      onSalva={onSalva}
      onEsci={onEsci}
      onCancellaAccount={onCancellaAccount}
    />
  );
}

type ProprietaCasaCliente = {
  personalizzazione: Personalizzazione;
  onSalva: (personalizzazione: Personalizzazione) => void;
  onEsci: () => void;
  onCancellaAccount: () => void;
};

function ImpostazioniCasaCliente({ personalizzazione, onSalva, onEsci, onCancellaAccount }: ProprietaCasaCliente) {
  // Si modifica una copia: la personalizzazione salvata cambia solo con "Save changes".
  const [bozza, setBozza] = useState<Personalizzazione>(personalizzazione);
  const [salvato, setSalvato] = useState(false);

  const modificata = JSON.stringify(bozza) !== JSON.stringify(personalizzazione);
  const nomeMancante = bozza.anziano.nome.trim() === "";

  function cambia(nuova: Personalizzazione) {
    setBozza(nuova);
    setSalvato(false);
  }

  function salva() {
    onSalva(bozza);
    setSalvato(true);
  }

  function cancellaTutto() {
    const conferma = window.confirm(
      "Delete your account? If you are the last family member of this home, the home and all its data are deleted too.",
    );
    if (conferma) {
      onCancellaAccount();
    }
  }

  // I campi seguono l'unità della bozza (l'obiettivo d'acqua passa subito a fl oz); si salva con "Save changes".
  return (
    <ContestoUnita value={bozza.unita}>
      <div className="pila-larga entrata pagina-stretta">
        <TitoloPagina titolo="Settings" sotto="Shared by everyone in the family." />

        <Scheda titolo="About them" icona="cuore">
          <ModuloAnziano valore={bozza.anziano} onCambia={(anziano) => cambia({ ...bozza, anziano: anziano })} />
        </Scheda>
        <Scheda titolo="Units" icona="goccia">
          <ModuloUnita valore={bozza.unita} onCambia={(unita) => cambia({ ...bozza, unita: unita })} />
        </Scheda>
        <Scheda titolo="Medications" icona="pillola">
          <ModuloFarmaci valore={bozza.farmaci} onCambia={(farmaci) => cambia({ ...bozza, farmaci: farmaci })} />
        </Scheda>
        <Scheda titolo="Cameras" icona="telecamera">
          <div className="pila-larga">
            <ModuloTelecamere
              valore={bozza.telecamere}
              onCambia={(telecamere) => cambia({ ...bozza, telecamere: telecamere })}
            />
            <ScorciatoiaZone />
          </div>
        </Scheda>
        <Scheda titolo="Front door" icona="porta">
          <ModuloPortone nomeAnziano={bozza.anziano.nome} />
        </Scheda>
        <Scheda titolo="Alerts and night hours" icona="campanella">
          <ModuloRegole
            valore={bozza.regole}
            nomeAnziano={bozza.anziano.nome}
            onCambia={(regole) => cambia({ ...bozza, regole: regole })}
          />
        </Scheda>

        <SchedaFamiglia />

        <Scheda titolo="Your account" icona="cestino">
          <div className="pila">
            <Pulsante variante="secondario" onClick={onEsci}>
              <Icona nome="indietro" /> Sign out
            </Pulsante>
            <p className="testo-secondario">
              Deleting your account removes you from this home. If you are the last one, the home and all its data are
              deleted too.
            </p>
            <Pulsante variante="pericolo" onClick={cancellaTutto}>
              <Icona nome="cestino" /> Delete my account
            </Pulsante>
          </div>
        </Scheda>

        <div className="barra-salva">
          {salvato && !modificata && (
            <span className="stato stato-buono">
              <Icona nome="spunta" dimensione={18} /> Saved
            </span>
          )}
          <Pulsante disattivato={!modificata || nomeMancante} onClick={salva}>
            Save changes
          </Pulsante>
        </div>
      </div>
    </ContestoUnita>
  );
}

// La famiglia della casa: tutti uguali (Marco, 06/12). Il codice di invito fa entrare altri familiari; uno nuovo
// blocca quello vecchio.
function SchedaFamiglia() {
  const [casa, setCasa] = useState<Casa | null>(null);
  const [errore, setErrore] = useState("");

  useEffect(() => {
    async function carica() {
      try {
        setCasa(await leggiCasa());
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, []);

  async function cambiaCodice() {
    if (!window.confirm("Make a new invite code? The old one will stop working.")) {
      return;
    }
    try {
      setCasa(await nuovoCodiceInvito());
    } catch (problema) {
      setErrore(messaggioErrore(problema));
    }
  }

  return (
    <Scheda titolo="Family" icona="famiglia">
      {casa === null && <p className="testo-secondario">{errore === "" ? "Loading…" : errore}</p>}
      {casa !== null && (
        <div className="pila">
          <p className="testo-secondario">
            Share this invite code with the family: after signing in, they choose "Join a home" and type it.
          </p>
          <p className="numero-medio" aria-label="Invite code">
            {casa.codice_invito}
          </p>
          <ul className="lista-semplice">
            {casa.membri.map((membro) => (
              <li key={membro.email} className="riga-lista">
                <strong>{membro.nome}</strong> <span className="testo-secondario testo-piccolo">{membro.email}</span>
              </li>
            ))}
          </ul>
          <Pulsante variante="secondario" onClick={cambiaCodice}>
            New invite code
          </Pulsante>
        </div>
      )}
    </Scheda>
  );
}
