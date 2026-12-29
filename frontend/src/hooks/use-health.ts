import { useEffect, useState, useCallback } from "react";
import { healthService } from "../services/health";
import type { HealthResponse } from "../types/api";

export type HealthStatus = "checking" | "healthy" | "degraded" | "offline";

export function useHealth(pollIntervalMs: number = 30000) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [status, setStatus] = useState<HealthStatus>("checking");
  const [isChecking, setIsChecking] = useState<boolean>(true);

  const checkHealth = useCallback(async () => {
    setIsChecking(true);
    try {
      const res = await healthService.getHealth();
      setHealth(res);
      if (res.status === "healthy" || res.database === "connected" || res.database === "healthy") {
        setStatus("healthy");
      } else {
        setStatus("degraded");
      }
    } catch {
      setStatus("offline");
      setHealth(null);
    } finally {
      setIsChecking(false);
    }
  }, []);

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, pollIntervalMs);
    return () => clearInterval(interval);
  }, [checkHealth, pollIntervalMs]);

  return { health, status, isChecking, refetch: checkHealth };
}
