export interface ZernioConnectionDraft {
  id: string;
  label: string;
  apiKey: string;
  saved: boolean;
}

export interface ZernioAccountSelection {
  id: string;
  posting_enabled?: boolean;
}

export interface ZernioSavedConnection {
  id: string;
  label: string;
  accounts?: ZernioAccountSelection[];
}

export function buildZernioConnectionSavePayload(args: {
  drafts: ZernioConnectionDraft[];
  savedConnections: ZernioSavedConnection[];
  accountsByConnection: ReadonlyMap<string, readonly ZernioAccountSelection[]>;
  postingSelections: Readonly<Record<string, boolean>>;
  targetConnectionId: string;
}) {
  const savedById = new Map(args.savedConnections.map((connection) => [connection.id, connection]));

  return args.drafts
    .filter((draft) => savedById.has(draft.id) || (
      draft.id === args.targetConnectionId && Boolean(draft.apiKey.trim())
    ))
    .map((draft) => {
      const isTarget = draft.id === args.targetConnectionId;
      const saved = savedById.get(draft.id);
      const accounts = args.accountsByConnection.get(draft.id) ?? saved?.accounts ?? [];

      return {
        id: draft.id,
        label: isTarget
          ? (draft.label.trim() || draft.id)
          : (saved?.label || draft.label.trim() || draft.id),
        ...(isTarget && draft.apiKey.trim() ? { api_key: draft.apiKey.trim() } : {}),
        accounts: accounts.map((account) => {
          const ref = draft.id + ":" + account.id;
          const hasTargetOverride = isTarget
            && Object.prototype.hasOwnProperty.call(args.postingSelections, ref);
          return {
            id: account.id,
            posting_enabled: hasTargetOverride
              ? args.postingSelections[ref]
              : Boolean(account.posting_enabled),
          };
        }),
      };
    });
}
