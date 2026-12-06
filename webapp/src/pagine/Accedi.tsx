// Accesso (Marco, 06/12): con email e password, o con Google. Chi non ha un account lo crea qui.
// Il pulsante di Google compare solo se la web app conosce l'id del client OAuth (VITE_GOOGLE_CLIENT_ID).
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import type { Sessione } from "../contratti";
import { accedi, accediConGoogle, messaggioErrore, registrati } from "../api";
import Campo from "../componenti/Campo";
import Icona from "../componenti/Icona";
import logo from "../logo.svg";

let ID_CLIENT_GOOGLE = "";
if (import.meta.env.VITE_GOOGLE_CLIENT_ID) {
  ID_CLIENT_GOOGLE = import.meta.env.VITE_GOOGLE_CLIENT_ID.trim();
}

// Quello che serve di Google Identity Services (lo script https://accounts.google.com/gsi/client).
type RispostaGoogle = { credential: string };
type GoogleIdentita = {
  accounts: {
    id: {
      initialize: (opzioni: { client_id: string; callback: (risposta: RispostaGoogle) => void }) => void;
      renderButton: (elemento: HTMLElement, opzioni: Record<string, string | number>) => void;
    };
  };
};
declare global {
  interface Window {
    google?: GoogleIdentita;
  }
}

type Proprieta = {
  onEntrato: (sessione: Sessione) => void;
};

export default function Accedi({ onEntrato }: Proprieta) {
  const [nuovoAccount, setNuovoAccount] = useState(false);
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problema, setProblema] = useState("");
  const [inCorso, setInCorso] = useState(false);

  async function invia(evento: FormEvent) {
    evento.preventDefault();
    setProblema("");
    setInCorso(true);
    try {
      if (nuovoAccount) {
        onEntrato(await registrati(email, password, nome));
      } else {
        onEntrato(await accedi(email, password));
      }
    } catch (errore) {
      setProblema(messaggioErrore(errore));
    }
    setInCorso(false);
  }

  async function conGoogle(idToken: string) {
    setProblema("");
    try {
      onEntrato(await accediConGoogle(idToken));
    } catch (errore) {
      setProblema(messaggioErrore(errore));
    }
  }

  let titolo = "Sign in";
  let testoPulsante = "Sign in";
  if (nuovoAccount) {
    titolo = "Create your account";
    testoPulsante = "Create account";
  }
  let mancaQualcosa = email.trim() === "" || password === "";
  if (nuovoAccount && (nome.trim() === "" || password.length < 8)) {
    mancaQualcosa = true;
  }

  return (
    <div className="pagina-sola pila-larga entrata pagina-stretta">
      <div className="titolo-pagina">
        <img src={logo} alt="" width={96} height={96} />
        <h1>{titolo}</h1>
        <p className="testo-secondario">Only your family can see your home's data.</p>
      </div>

      <div className="segmenti" role="group" aria-label="Sign in or create an account">
        <button type="button" className="segmento" aria-pressed={!nuovoAccount} onClick={() => setNuovoAccount(false)}>
          Sign in
        </button>
        <button type="button" className="segmento" aria-pressed={nuovoAccount} onClick={() => setNuovoAccount(true)}>
          New account
        </button>
      </div>

      <form className="scheda pila-larga" onSubmit={invia}>
        {nuovoAccount && <Campo etichetta="Your name" valore={nome} onCambia={setNome} segnaposto="e.g. Marta" />}
        <Campo etichetta="Email" tipo="email" valore={email} onCambia={setEmail} segnaposto="you@example.com" />
        <Campo
          etichetta="Password"
          tipo="password"
          valore={password}
          onCambia={setPassword}
          aiuto={nuovoAccount ? "At least 8 characters." : undefined}
        />
        {problema !== "" && (
          <p className="campo-aiuto" role="alert" style={{ color: "var(--critico-testo)" }}>
            {problema}
          </p>
        )}
        <button
          type="submit"
          className="pulsante pulsante-principale pulsante-largo"
          disabled={mancaQualcosa || inCorso}
        >
          {inCorso ? "Please wait…" : testoPulsante} <Icona nome="freccia" />
        </button>
        {ID_CLIENT_GOOGLE !== "" && <PulsanteGoogle onCredenziale={conGoogle} />}
      </form>

      <Link to="/" className="pulsante pulsante-secondario">
        <Icona nome="indietro" /> Back
      </Link>
    </div>
  );
}

// Il pulsante "Continue with Google" disegnato da Google: alla fine dà un id_token da mandare al nostro server.
function PulsanteGoogle({ onCredenziale }: { onCredenziale: (idToken: string) => void }) {
  const contenitore = useRef<HTMLDivElement>(null);

  // Si prepara una volta sola: onCredenziale usa solo funzioni che non cambiano (messaggio d'errore e accesso).
  useEffect(() => {
    function rispostaDiGoogle(risposta: RispostaGoogle) {
      onCredenziale(risposta.credential);
    }
    function disegna() {
      if (window.google === undefined || contenitore.current === null) {
        return;
      }
      window.google.accounts.id.initialize({ client_id: ID_CLIENT_GOOGLE, callback: rispostaDiGoogle });
      window.google.accounts.id.renderButton(contenitore.current, {
        theme: "outline",
        size: "large",
        shape: "pill",
        text: "continue_with",
        width: 300,
      });
    }
    // lo script si carica una volta sola, anche tornando su questa pagina
    if (window.google !== undefined) {
      disegna();
      return;
    }
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = disegna;
    document.head.appendChild(script);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- il pulsante di Google si disegna una volta sola
  }, []);

  return <div ref={contenitore} className="pulsante-google" />;
}
