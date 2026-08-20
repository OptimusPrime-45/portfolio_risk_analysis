import type { ISODateTime, Timestamped, UUID } from "./common";
import type { Role, Segment } from "./enums";

/** `GET /api/v1/auth/me` and the `user` object on the login response. */
export interface SessionUser {
  id: UUID;
  email: string;
  full_name: string;
  role: Role;
}

export interface User extends SessionUser, Timestamped {
  phone?: string | null;
  is_active?: boolean;
  last_login_at?: ISODateTime | null;
  created_by?: UUID | null;
}

export interface AdvisorProfile {
  id: UUID;
  user_id: UUID;
  employee_code: string;
  branch: string;
  segment_focus: Segment;
  can_override_thresholds: boolean;
}

/** `POST /api/v1/auth/login` request. */
export interface LoginRequest {
  email: string;
  password: string;
}

/** `POST /api/v1/auth/login` and `POST /api/v1/auth/refresh` response. */
export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: SessionUser;
}

/**
 * What the app knows about the signed-in user on the client. Derived from the
 * httpOnly session cookie by the root layout — never from localStorage.
 */
export interface Session {
  user: SessionUser;
}

export interface LoginFormState {
  ok: boolean;
  error?: string;
  /** Echoed back so the form can keep the typed email after a failure. */
  email?: string;
}

export const EMPTY_LOGIN_STATE: LoginFormState = { ok: false };
