// Logo di SAGE: la campanella color burro su fondo salvia (logo.svg) e il nome.
import { Link } from "react-router";
import logo from "../logo.svg";

export default function Logo({ verso }: { verso: string }) {
  return (
    <Link to={verso} className="logo" aria-label="SAGE home">
      <img className="logo-icona" src={logo} alt="" width={46} height={46} />
      <span className="logo-nome">SAGE</span>
    </Link>
  );
}
