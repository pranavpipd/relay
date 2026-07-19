/** Mask a connected user's display string so the email domain doesn't leak.
 *
 *  We surface lines like "Connected as alex@example.com" in several places.
 *  For a demo we want just "Connected as alex" — the domain is operational
 *  detail no audience needs.
 *
 *  Examples:
 *    maskUser("alex@example.com")          → "alex"
 *    maskUser("Alex Doe")                  → "Alex Doe"
 *    maskUser(null, "Alex Doe")            → "Alex Doe"
 *    maskUser(null, null)                  → "(unknown)"
 */
export function maskUser(
  email: string | null | undefined,
  displayName?: string | null,
): string {
  if (displayName && displayName.trim()) return displayName.trim();
  if (!email) return "(unknown)";
  const at = email.indexOf("@");
  if (at <= 0) return email;
  return email.slice(0, at);
}
