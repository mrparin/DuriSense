import { ApiError, apiFetch } from "./api";
import { BASE_PATH } from "./base-path";

export type SessionUser = {
  full_name: string;
  roles: string[];
};

export function workspacePath(user: Pick<SessionUser, "roles">): string {
  if (user.roles.includes("ADMIN")) return "/admin/users";
  return user.roles.includes("RESEARCHER") && !user.roles.includes("FARMER") ? "/research" : "/farms";
}

let leavingUntil = 0;

/**
 * Opens another page with a full load. Used when somebody signs in or out: it cannot get stuck half way like a change
 * of page inside the app, and it throws away the pages kept in memory for the previous account.
 */
export function leaveTo(path: string): void {
  // The first call decides: a request that fails while the page is closing must not send people somewhere else.
  // Only for a moment, so that a page load that failed can be tried again.
  if (Date.now() < leavingUntil) return;
  leavingUntil = Date.now() + 5000;
  window.location.replace(BASE_PATH + path);
}

/** Ends the session. Having been signed out already is just as good. */
export async function signOut(): Promise<void> {
  try {
    await apiFetch("/auth/logout", { method: "POST" });
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) throw error;
  }
}
