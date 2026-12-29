import { request } from "./api";
import type { TokenResponse, UserLoginRequest, UserRegisterRequest, UserResponse } from "../types/api";

const TOKEN_KEY = "optiql_token";
const USER_KEY = "optiql_user";

export const authService = {
  getToken(): string | null {
    if (typeof window === "undefined") return null;
    return localStorage.getItem(TOKEN_KEY);
  },

  setToken(token: string) {
    if (typeof window === "undefined") return;
    localStorage.setItem(TOKEN_KEY, token);
  },

  removeToken() {
    if (typeof window === "undefined") return;
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },

  getStoredUser(): UserResponse | null {
    if (typeof window === "undefined") return null;
    const data = localStorage.getItem(USER_KEY);
    if (!data) return null;
    try {
      return JSON.parse(data);
    } catch {
      return null;
    }
  },

  setStoredUser(user: UserResponse) {
    if (typeof window === "undefined") return;
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },

  async register(data: UserRegisterRequest): Promise<TokenResponse> {
    const res = await request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
    this.setToken(res.access_token);
    this.setStoredUser(res.user);
    return res;
  },

  async login(data: UserLoginRequest): Promise<TokenResponse> {
    const res = await request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
    });
    this.setToken(res.access_token);
    this.setStoredUser(res.user);
    return res;
  },

  async getMe(): Promise<UserResponse> {
    const res = await request<UserResponse>("/auth/me", {
      method: "GET",
    });
    this.setStoredUser(res);
    return res;
  },

  logout() {
    this.removeToken();
  },
};
