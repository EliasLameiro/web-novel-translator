import { useLocation } from "react-router";
import { usePause } from "../hooks/usePause";

export function PauseBanner() {
  const { paused, toggle } = usePause();
  const { pathname } = useLocation();
  if (!paused || pathname === "/queue") return null;
  return (
    <div className="pause-banner" role="status">
      Las traducciones están en pausa.
      <button disabled={toggle.isPending} onClick={() => toggle.mutate(false)}>
        Reanudar
      </button>
    </div>
  );
}
