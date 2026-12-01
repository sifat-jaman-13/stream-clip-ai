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
  // Explicit UI focus and active captures remain authoritative. After those,
  // resolve the current channel URL before a stale creator_id left by a previous
  // workspace selection; equivalent Twitch/YouTube URLs reuse the saved profile.
  const preferredIds = [
    hints.pinnedId,
    hints.activeId,
    hints.preferredId,
  ];

  for (const candidate of preferredIds) {
    const id = String(candidate || "").trim();
    if (id && validIds.has(id)) return id;
  }

  for (const target of [hints.currentTarget, hints.settingsTarget]) {
    const key = creatorTargetKey(String(target || ""));
    if (!key) continue;
    const match = creators.find((creator) => creatorTargetKey(creator.target) === key);
    if (match) return match.id;
  }

  const settingsId = String(hints.settingsCreatorId || "").trim();
  return settingsId && validIds.has(settingsId) ? settingsId : "";
}
