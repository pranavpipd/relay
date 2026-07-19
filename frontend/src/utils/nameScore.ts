import type { ContactCandidate, ExtractedParticipant } from "../types";

/** Crude name similarity, 0..~1.8. Strips "TEST-" prefix, lowercases, tokenizes
 *  on non-letters, then combines Jaccard token overlap with first/last-name
 *  match bonuses. Good-enough ranking for the demo. */
export function nameScore(transcriptName: string, contactName: string): number {
  const norm = (s: string) =>
    s
      .replace(/^TEST-/i, "")
      .toLowerCase()
      .split(/[^a-z]+/)
      .filter(Boolean);
  const a = norm(transcriptName);
  const b = norm(contactName);
  if (!a.length || !b.length) return 0;
  const setA = new Set(a);
  const setB = new Set(b);
  let overlap = 0;
  for (const t of setA) if (setB.has(t)) overlap += 1;
  const jaccard = overlap / new Set([...setA, ...setB]).size;
  const lastNameBonus = a[a.length - 1] === b[b.length - 1] ? 0.5 : 0;
  const firstNameBonus = a[0] === b[0] ? 0.3 : 0;
  return jaccard + lastNameBonus + firstNameBonus;
}

export function rankContacts(
  participant: ExtractedParticipant,
  pool: ContactCandidate[],
  topN = 3,
): { contact: ContactCandidate; score: number }[] {
  return pool
    .map((c) => ({ contact: c, score: nameScore(participant.transcript_name, c.name) }))
    .sort((a, b) => b.score - a.score)
    .slice(0, topN)
    .filter((r) => r.score > 0);
}
