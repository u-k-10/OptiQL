import { request } from "./api";
import type { HistoryDetailResponse, HistoryListResponse } from "../types/api";

export const historyService = {
  async getHistory(params?: {
    page?: number;
    limit?: number;
    dialect?: string;
    status?: string;
  }): Promise<HistoryListResponse> {
    const query = new URLSearchParams();
    if (params?.page) query.set("page", params.page.toString());
    if (params?.limit) query.set("limit", params.limit.toString());
    if (params?.dialect) query.set("dialect", params.dialect);
    if (params?.status) query.set("status", params.status);

    const qs = query.toString();
    const endpoint = qs ? `/history?${qs}` : "/history";
    return request<HistoryListResponse>(endpoint, {
      method: "GET",
    });
  },

  async getHistoryDetail(id: number): Promise<HistoryDetailResponse> {
    return request<HistoryDetailResponse>(`/history/${id}`, {
      method: "GET",
    });
  },

  async deleteHistory(id: number): Promise<{ status: string; id: number }> {
    return request<{ status: string; id: number }>(`/history/${id}`, {
      method: "DELETE",
    });
  },
};
