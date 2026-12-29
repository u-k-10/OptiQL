import { request } from "./api";
import type {
  BenchmarkRequest,
  BenchmarkResponse,
  PlanAnalysisRequest,
  PlanAnalysisResponse,
} from "../types/api";

export const planService = {
  async analyzePlan(payload: PlanAnalysisRequest): Promise<PlanAnalysisResponse> {
    return request<PlanAnalysisResponse>("/plan/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async compareBenchmark(payload: BenchmarkRequest): Promise<BenchmarkResponse> {
    return request<BenchmarkResponse>("/benchmark", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
