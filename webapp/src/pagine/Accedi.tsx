// Accesso (Marco, 06/12): con email e password (13/12: niente Google). Chi non ha un account lo crea qui.
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import type { Sessione } from "../contratti";
import { accedi, messaggioErrore, registrati } from "../api";
import Campo from "../componenti/Campo";
import Icona from "../componenti/Icona";
import logo from "../logo.svg";

// L'espressione ufficiale dello standard HTML per un indirizzo email valido (Marco, 13/12), la stessa del server
// (backend/account.py): https://html.spec.whatwg.org/multipage/input.html#valid-e-mail-address
const EMAIL_VALIDA =
  /^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$/;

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
    if (!EMAIL_VALIDA.test(email.trim())) {
      setProblema("This email address is not valid.");
      return;
    }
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
      </form>

      <Link to="/" className="pulsante pulsante-secondario">
        <Icona nome="indietro" /> Back
      </Link>
    </div>
  );
}
