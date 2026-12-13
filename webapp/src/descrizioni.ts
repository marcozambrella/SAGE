// Come si racconta un evento a una famiglia: icona, titolo, dettaglio e gravità (per il colore e l'etichetta).
import type { NomeIcona } from "./componenti/Icona";
import type { Evento, Personalizzazione, TipoContenitore, TipoEvento, Unita } from "./contratti";
import type { QuantoMangiatoAMano } from "./inserimenti";
import { durata, maiuscola, millilitri, oraDaMostrare, quanti } from "./formato";

export type Gravita = "critico" | "attenzione" | "buono" | "neutro";

export type Descrizione = {
  icona: NomeIcona;
  titolo: string;
  dettaglio: string;
  gravita: Gravita;
};

export const NOMI_CONTENITORI: Record<TipoContenitore, string> = {
  bicchiere: "glass",
  bottiglia: "bottle",
  tazza: "cup",
};

function nomeFarmaco(farmacoId: string, personalizzazione: Personalizzazione): string {
  for (const farmaco of personalizzazione.farmaci) {
    if (farmaco.id === farmacoId) {
      return farmaco.nome;
    }
  }
  return "a medication";
}

// Minuti tra inizio e fine dell'evento (0 se non c'è la fine).
// La stanza di una telecamera della personalizzazione; se non c'è, quella scritta nell'evento.
function stanzaDellaTelecamera(telecameraId: string, personalizzazione: Personalizzazione, riserva: string): string {
  for (const telecamera of personalizzazione.telecamere) {
    if (telecamera.id === telecameraId && telecamera.stanza !== "") {
      return telecamera.stanza;
    }
  }
  return riserva;
}

function minutiTra(inizio: string, fine: string | null): number {
  if (fine === null) {
    return 0;
  }
  return (new Date(fine).getTime() - new Date(inizio).getTime()) / 60000;
}

// Quanto ha mangiato, a parole: niente numeri, il modello del piatto non è abbastanza preciso per una percentuale.
export function testoQuantoMangiato(quanto: QuantoMangiatoAMano | null): string {
  // Solo un familiare può segnare un pasto saltato (inserimenti a mano).
  if (quanto === "niente") {
    return "Skipped the meal";
  }
  if (quanto === "meno_di_meta") {
    return "Ate less than half";
  }
  if (quanto === "meta") {
    return "Ate about half";
  }
  if (quanto === "tutto") {
    return "Ate everything";
  }
  return "Amount not measured";
}

// unita: quella del contesto (unita.ts), non personalizzazione.unita: nella casa demo la sceglie il browser.
export function descriviEvento(evento: Evento, personalizzazione: Personalizzazione, unita: Unita): Descrizione {
  if (evento.tipo === "caduta") {
    let dettaglio = "Still on the floor when the video ended";
    if (evento.valori.secondi_a_terra !== null) {
      dettaglio = "On the floor for " + Math.round(evento.valori.secondi_a_terra) + " seconds";
    }
    return {
      icona: "avviso",
      titolo: "Fall in the " + evento.stanza.toLowerCase(),
      dettaglio: dettaglio,
      gravita: "critico",
    };
  }
  if (evento.tipo === "uscita") {
    // Se era in un orario vietato lo dice il backend (null: non ancora valutato).
    if (evento.valori.in_orario_vietato === true) {
      return { icona: "porta", titolo: "Went out", dettaglio: "During no-exit hours", gravita: "critico" };
    }
    if (evento.valori.in_orario_vietato === false) {
      return { icona: "porta", titolo: "Went out", dettaglio: "Outside no-exit hours", gravita: "neutro" };
    }
    return { icona: "porta", titolo: "Went out", dettaglio: "Through the front door", gravita: "neutro" };
  }
  if (evento.tipo === "bevuta") {
    const valori = evento.valori;
    const contenitore = NOMI_CONTENITORI[valori.contenitore];
    // Livello non visibile ma stimato dai sorsi (Marco, 08/12 e 10/12: 25 ml a sorso, al massimo 100 ml): si dice "about".
    if (valori.stimato) {
      return {
        icona: "goccia",
        titolo: "Drank about " + millilitri(valori.ml, unita),
        dettaglio: "Estimated from " + quanti(valori.sorsi, "sip", "sips"),
        gravita: "buono",
      };
    }
    // Livello non visibile (tazza opaca): ha bevuto, ma quanto non si sa. Non è "0 ml".
    if (!valori.livello_visibile) {
      return {
        icona: "goccia",
        titolo: "Drink — level not visible",
        dettaglio: "Not measured: the level can't be seen in this " + contenitore,
        gravita: "neutro",
      };
    }
    const capienza = millilitri(valori.capienza_ml, unita);
    const dettaglio = "Level dropped " + Math.round(valori.percentuale) + "% in a " + capienza + " " + contenitore;
    return {
      icona: "goccia",
      titolo: "Drank " + millilitri(valori.ml, unita),
      dettaglio: dettaglio,
      gravita: "buono",
    };
  }
  if (evento.tipo === "farmaco") {
    // Una bevuta subito dopo la pillola è una prova in più (Marco, 08/12): lo si dice.
    let conBevuta = "";
    if (evento.valori.bevuta_dopo) {
      conBevuta = " · taken with a drink";
    }
    // Quale farmaco fosse di solito non si riconosce (Marco, 09/12: "non lo riconoscerà mai"): niente "not
    // recognised", è una pillola presa come le altre.
    // Senza portapillole (Marco, 10/12) è solo una pillola possibile, vista dal modello dei gesti (13/12): la
    // famiglia la conferma con la clip in Medications.
    if (!evento.valori.dal_portapillole && evento.valori.confermato === true) {
      return {
        icona: "pillola",
        titolo: "Took a pill",
        dettaglio: "Hand to the mouth" + conBevuta + " · confirmed by the family",
        gravita: "buono",
      };
    }
    if (!evento.valori.dal_portapillole) {
      return {
        icona: "pillola",
        titolo: "Maybe took a pill",
        dettaglio: "Hand to the mouth" + conBevuta + " · confirm it with the clip in Medications",
        gravita: "neutro",
      };
    }
    if (evento.valori.farmaco_id === null) {
      return {
        icona: "pillola",
        titolo: "Took a pill",
        dettaglio: "Hand to the pill box, then to the mouth" + conBevuta,
        gravita: "buono",
      };
    }
    const nome = nomeFarmaco(evento.valori.farmaco_id, personalizzazione);
    const dettaglioFarmaco = "Pill box opened, hand to mouth" + conBevuta;
    return { icona: "pillola", titolo: "Took " + nome, dettaglio: dettaglioFarmaco, gravita: "buono" };
  }
  if (evento.tipo === "pasto") {
    const cibi = maiuscola(evento.valori.cibi.join(", "));
    const quanto = evento.valori.quanto_mangiato;
    return {
      icona: "pasto",
      titolo: cibi,
      dettaglio: testoQuantoMangiato(quanto),
      // Neutro: il colore (arancione, giallo, verde) lo porta la barra del pasto.
      gravita: "neutro",
    };
  }
  if (evento.tipo === "sonno") {
    // Un pezzo di tempo a letto (la notte può averne più d'uno, tra le alzate). Si scrive "in bed" e mai "asleep":
    // dalle telecamere non si può sapere se dorme davvero (Marco, 02/12).
    if (evento.fine === null) {
      return { icona: "letto", titolo: "Went to bed", dettaglio: "Still in bed", gravita: "neutro" };
    }
    const sveglio = oraDaMostrare(evento.fine, personalizzazione.fuso_orario, unita);
    const dettaglioSonno = "In bed for " + durata(minutiTra(evento.inizio, evento.fine)) + " · got up at " + sveglio;
    return { icona: "letto", titolo: "In bed", dettaglio: dettaglioSonno, gravita: "neutro" };
  }
  if (evento.tipo === "agitazione") {
    let dettaglio = "Walking back and forth";
    if (evento.fine !== null) {
      dettaglio = "Walked back and forth for " + durata(minutiTra(evento.inizio, evento.fine));
    }
    dettaglio = dettaglio + " · turned around " + evento.valori.inversioni + " times";
    return { icona: "passi", titolo: "Restless pacing", dettaglio: dettaglio, gravita: "attenzione" };
  }
  if (evento.tipo === "inattivita") {
    // Urgente come cadute e uscite: l'inizio è l'ultima volta che si è vista una persona.
    const ultimaVolta = oraDaMostrare(evento.inizio, personalizzazione.fuso_orario, unita);
    const stanza = stanzaDellaTelecamera(evento.valori.ultima_telecamera_id, personalizzazione, evento.stanza);
    const dettaglio = "Last seen at " + ultimaVolta + " in the " + stanza.toLowerCase();
    if (evento.fine === null) {
      return {
        icona: "clessidra",
        titolo: "No one seen since " + ultimaVolta,
        dettaglio: dettaglio,
        gravita: "critico",
      };
    }
    const titolo = "No one seen for " + durata(minutiTra(evento.inizio, evento.fine));
    return { icona: "clessidra", titolo: titolo, dettaglio: dettaglio, gravita: "critico" };
  }
  if (evento.tipo === "visita_bagno") {
    let dettaglio = "Went into the bathroom";
    if (evento.fine !== null) {
      dettaglio = "In the bathroom for " + durata(minutiTra(evento.inizio, evento.fine));
    }
    return { icona: "bagno", titolo: "Bathroom visit", dettaglio: dettaglio, gravita: "neutro" };
  }
  // alzata_notturna
  const minuti = minutiTra(evento.inizio, evento.fine);
  const dettaglio = durata(minuti) + " out of bed · " + evento.valori.stanze.join(", ");
  return { icona: "luna", titolo: "Got up at night", dettaglio: dettaglio, gravita: "attenzione" };
}

// L'icona di un cambio di routine, secondo "cosa" è cambiato (contratti: CambiamentoRoutine).
export function iconaCambiamento(cosa: string): NomeIcona {
  if (cosa === "sveglia") {
    return "sole";
  }
  if (cosa === "acqua") {
    return "goccia";
  }
  if (cosa === "pasti") {
    return "pasto";
  }
  if (cosa === "sonno") {
    return "letto";
  }
  if (cosa === "agitazione") {
    return "passi";
  }
  if (cosa === "bagno") {
    return "bagno";
  }
  if (cosa === "uscite") {
    return "porta";
  }
  return "andamento";
}

// Quante bevute hanno il livello non visibile: non sono nei ml del giorno e si contano a parte.
export function bevuteNonMisurate(eventi: Evento[]): number {
  let quante = 0;
  for (const evento of eventi) {
    // Una bevuta stimata dai sorsi ha i suoi ml: non è "non misurata".
    if (evento.tipo === "bevuta" && !evento.valori.livello_visibile && !evento.valori.stimato) {
      quante = quante + 1;
    }
  }
  return quante;
}

// La confidenza a parole, sempre con la percentuale (Marco, 08/12): "Likely (72%)".
export function testoConfidenza(confidenza: number): string {
  let parola = "Unsure";
  if (confidenza >= 0.45) {
    parola = "Possible";
  }
  if (confidenza >= 0.65) {
    parola = "Likely";
  }
  if (confidenza >= 0.85) {
    parola = "Very likely";
  }
  return parola + " (" + Math.round(confidenza * 100) + "%)";
}

// Stanza e confidenza sotto un evento: "Living room · Likely (72%)". Le bevute stimate dai sorsi non hanno la parola
// di confidenza (Marco, 09/12): basta "Estimated from K sips" nel dettaglio.
export function stanzaEConfidenza(evento: Evento): string {
  if (evento.tipo === "bevuta" && evento.valori.stimato) {
    return evento.stanza;
  }
  return evento.stanza + " · " + testoConfidenza(evento.confidenza);
}

// "+1 drink not measured", "+2 drinks not measured"; vuoto se non ce ne sono.
export function testoNonMisurate(quante: number): string {
  if (quante === 0) {
    return "";
  }
  if (quante === 1) {
    return "+1 drink not measured";
  }
  return "+" + quante + " drinks not measured";
}

// ---------- History (Marco, 03/12): ogni voce ha un tipo, con icona, colore e parola ----------

// Le corsie della linea del tempo della History: ogni tipo di evento (e di inserimento a mano) sta in una categoria,
// con il suo nome e il suo pastello (gonfiabile.css).
export type Categoria = "allarmi" | "acqua" | "cibo" | "farmaci" | "notte" | "attivita";

export const CATEGORIE: { categoria: Categoria; nome: string; area: string }[] = [
  { categoria: "allarmi", nome: "Alerts", area: "area-allarmi" },
  { categoria: "acqua", nome: "Water", area: "area-acqua" },
  { categoria: "cibo", nome: "Food", area: "area-cibo" },
  { categoria: "farmaci", nome: "Medications", area: "area-farmaci" },
  { categoria: "notte", nome: "Night", area: "area-notte" },
  { categoria: "attivita", nome: "Activity", area: "area-attivita" },
];

// "dose" è la dose segnata a mano dalla famiglia.
export type TipoVoce = TipoEvento | "dose";

export type Etichetta = {
  parola: string;
  icona: NomeIcona;
  categoria: Categoria;
};

export function etichettaDelTipo(tipo: TipoVoce): Etichetta {
  if (tipo === "caduta") {
    return { parola: "Fall", icona: "avviso", categoria: "allarmi" };
  }
  if (tipo === "uscita") {
    return { parola: "Exit", icona: "porta", categoria: "allarmi" };
  }
  if (tipo === "inattivita") {
    return { parola: "Inactivity", icona: "clessidra", categoria: "allarmi" };
  }
  if (tipo === "bevuta") {
    return { parola: "Water", icona: "goccia", categoria: "acqua" };
  }
  if (tipo === "pasto") {
    return { parola: "Meal", icona: "pasto", categoria: "cibo" };
  }
  if (tipo === "farmaco" || tipo === "dose") {
    return { parola: "Medication", icona: "pillola", categoria: "farmaci" };
  }
  if (tipo === "sonno") {
    return { parola: "In bed", icona: "letto", categoria: "notte" };
  }
  if (tipo === "alzata_notturna") {
    return { parola: "Night rise", icona: "luna", categoria: "notte" };
  }
  if (tipo === "agitazione") {
    return { parola: "Agitation", icona: "passi", categoria: "attivita" };
  }
  return { parola: "Bathroom", icona: "bagno", categoria: "attivita" };
}
