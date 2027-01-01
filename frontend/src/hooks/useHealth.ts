import { useCallback, useEffect, useState } from "react";
import { getHealth, type Health } from "../api";

export type State =
  | { phase: "loading" }
  | { phase: "ok"; health: Health }
  | { phase: "error"; message: string };

export function useHealth(): {
  state: State;
  refresh: () => void;
} {
  const [state, setState] = useState<State>({ phase: "loading" });

  const refresh = useCallback(() => {
    setState({ phase: "loading" });
    getHealth()
      .then((health) => setState({ phase: "ok", health }))
      .catch((err: Error) => setState({ phase: "error", message: err.message }));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { state, refresh };
}