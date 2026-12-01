import type { Creator } from "./types";
import { creatorTargetKey } from "./creatorTarget.ts";

export interface CreatorFocusHints {
  pinnedId?: string;
  activeId?: string;
  preferredId?: string;
  settingsCreatorId?: string;
  settingsTarget?: string;
  currentTarget?: string;
}

/**
 * Resolve the Live Studio focus against the current creator list.
 * A stale remembered ID must never mask a valid active or saved creator.
 */
export function resolveFocusedCreatorId(
  creators: Pick<Creator, "id" | "target">[],
  hints: CreatorFocusHints,
): string {
  const validIds = new Set(creators.map((creator) => creator.id));
  // An active capture remains the strongest focus. Otherwise, a channel URL
  // entered in Live Studio is authoritative over remembered IDs from the
  // Creators page or a previous shared-settings snapshot.
  const activeId = String(hints.activeId || "").trim();
  if (activeId && validIds.has(activeId)) return activeId;

  for (const target of [hints.currentTarget, hints.settingsTarget]) {
    const key = creatorTargetKey(String(target || ""));
    if (!key) continue;
    const match = creators.find((creator) => creatorTargetKey(creator.target) === key);
    if (match) return match.id;
  }

  // Explicit card focus is still honored when there is no resolvable URL.
  const preferredIds = [hints.pinnedId, hints.preferredId, hints.settingsCreatorId];
  for (const candidate of preferredIds) {
    const id = String(candidate || "").trim();
    if (id && validIds.has(id)) return id;
  }

  return "";
}
