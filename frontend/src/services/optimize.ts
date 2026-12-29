import { request } from "./api";
import type { OptimizeRequest, OptimizeResponse } from "../types/api";

export const optimizeService = {
  async optimizeQuery(payload: OptimizeRequest): Promise<OptimizeResponse> {
    return request<OptimizeResponse>("/optimize", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
