import type { Me } from "@pineflow/api-client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/auth/me"), staleTime: 60_000, retry: false });

export const useTimezone = () => useMe().data?.user.timezone ?? "UTC";
