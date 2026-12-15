const VALID_ROLES = new Set([
  "admin",
  "user",
]);

export function validateUser(user) {
  if (
    !user ||
    typeof user.user_id !== "string" ||
    !user.user_id ||
    !VALID_ROLES.has(user.role) ||
    user.is_active !== true
  ) {
    throw new Error(
      "Your account is not authorized. Please contact an administrator."
    );
  }

  return user;
}
