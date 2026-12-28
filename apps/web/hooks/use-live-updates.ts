import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { API_URL } from "@/lib/api";
import { getToken } from "@/lib/auth";

export type LiveStatus = "connecting" | "live" | "offline";

/** The server only says which data changed. The numbers always come from the API and its database. */
export function useLiveUpdates(workspaceId: string | undefined): LiveStatus {
  const client = useQueryClient();
  const [status, setStatus] = useState<LiveStatus>("connecting");

  useEffect(() => {
    if (!workspaceId) return;
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    let stopped = false;

    async function connect() {
      const token = await getToken();
      if (stopped || !token) return;
      socket = new WebSocket(`${API_URL.replace(/^http/, "ws")}/api/v1/ws/dashboard`);
      socket.onopen = () => socket?.send(JSON.stringify({ token, workspace_id: workspaceId }));
      socket.onmessage = ({ data }) => {
        const message = JSON.parse(data) as { type: string; topics?: string[] };
        if (message.type === "ready") {
          if (attempts > 0) void client.invalidateQueries(); // Catch up on anything missed while offline.
          attempts = 0;
          setStatus("live");
        }
        for (const topic of message.topics ?? []) void client.invalidateQueries({ queryKey: [topic] });
      };
      socket.onclose = () => {
        if (stopped) return;
        setStatus("offline");
        attempts += 1;
        timer = setTimeout(() => void connect(), Math.min(30_000, 1000 * 2 ** attempts));
      };
    }

    void connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [client, workspaceId]);

  return status;
}
