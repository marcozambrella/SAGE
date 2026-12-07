// Portone di casa (Marco, 25/11): SAGE conta le uscite solo dalla porta di casa. Dal 06/12 la porta si disegna sul PC
// di casa (dal 07/12 nella pagina per collegare le telecamere): il programma conta le zone "porta" disegnate
// (regole.portone_zona_id resta null, cioè valgono tutte quelle disegnate), quindi basta disegnare solo il portone.
import Icona from "../componenti/Icona";

export default function ModuloPortone({ nomeAnziano }: { nomeAnziano: string }) {
  return (
    <div className="pila">
      <div>
        <span className="stato stato-neutro">
          <Icona nome="porta" dimensione={18} /> Set on the home computer
        </span>
      </div>
      <p>
        SAGE counts {nomeAnziano} going out only through the front door. A balcony, garden or cellar door won't set off
        the exit alert.
      </p>
      <p className="testo-secondario">
        When you connect the cameras with SAGE Home, draw the front door on the camera picture (the download guide shows
        how). Draw only the front door: every door you draw counts as a way out.
      </p>
    </div>
  );
}
