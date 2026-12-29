import { request } from "./api";
import type { HealthResponse } from "../types/api";

export const healthService = {
  async getHealth(): Promise<HealthResponse> {
    return request<HealthResponse>("/health", {
      method: "GET",
    });
  },
};
