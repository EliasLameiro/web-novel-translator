import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";

interface PauseState {
  paused: boolean;
}

export function usePause() {
  const client = useQueryClient();
  const state = useQuery({ queryKey: ["pause"], queryFn: () => api.get<PauseState>("/jobs/pause") });
  const toggle = useMutation({
    mutationFn: (paused: boolean) => api.put<PauseState>("/jobs/pause", { paused }),
    onSuccess: (data) => client.setQueryData(["pause"], data),
  });
  return { paused: state.data?.paused ?? false, toggle };
}
