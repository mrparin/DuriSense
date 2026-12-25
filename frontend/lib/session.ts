export type SessionUser = {
  full_name: string;
  roles: string[];
};

export function workspacePath(user: Pick<SessionUser, "roles">): string {
  if (user.roles.includes("ADMIN")) return "/admin/users";
  return user.roles.includes("RESEARCHER") && !user.roles.includes("FARMER") ? "/research" : "/farms";
}
