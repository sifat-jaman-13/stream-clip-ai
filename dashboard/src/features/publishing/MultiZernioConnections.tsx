import { useEffect, useMemo, useState } from "react";
import { AlertCircle, Camera, CheckCircle2, CirclePlay, RefreshCw, Save, Trash2, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { PublishingAccount, PublishingConnection, Workspace } from "../../workspace";
import "./MultiZernioConnections.css";
import { buildZernioConnectionSavePayload } from "./zernioForm.ts";

type ConnectionDraft = { id: string; label: string; apiKey: string; saved: boolean; slotNumber: number };
const EMPTY_CONNECTIONS: PublishingConnection[] = [];
const platformDetails: Record<string, { label: string; icon: LucideIcon }> = {
  facebook: { label: "Facebook", icon: Users },
  instagram: { label: "Instagram", icon: Camera },
  youtube: { label: "YouTube", icon: CirclePlay },
};

function createDrafts(connections: PublishingConnection[] = []): ConnectionDraft[] {
  const slots: Array<PublishingConnection | undefined> = Array.from({ length: 5 });
  const unplaced: PublishingConnection[] = [];

  for (const connection of connections) {
    const match = /^(?:streamsnip-zernio-)?slot-([1-5])$/i.exec(connection.id);
    const preferredSlot = match ? Number(match[1]) - 1 : -1;
    if (preferredSlot >= 0 && !slots[preferredSlot]) slots[preferredSlot] = connection;
    else unplaced.push(connection);
  }

  for (const connection of unplaced) {
    const freeSlot = slots.findIndex((slot) => !slot);
    if (freeSlot < 0) break;
    slots[freeSlot] = connection;
  }

  return slots.map((connection, index) => {
    const slotNumber = index + 1;
    if (!connection) {
      return {
        id: "streamsnip-zernio-slot-" + slotNumber,
        label: "Zernio connection " + slotNumber,
        apiKey: "",
        saved: false,
        slotNumber,
      };
    }

    const savedLabel = String(connection.label || "").trim();
    const genericLabel = /^zernio(?: api)? connection(?: [1-5])?$/i.test(savedLabel);
    return {
      id: connection.id,
      label: !savedLabel || genericLabel ? "Zernio connection " + slotNumber : savedLabel,
      apiKey: "",
      saved: Boolean(connection.api_key_set),
      slotNumber,
    };
  });
}
function accountHandle(account: PublishingAccount) {
  return account.username
    ? (account.username.startsWith("@") ? account.username : "@" + account.username)
    : account.name || account.id;
}
function showToast(tone: "success" | "error" | "info", title: string, message?: string) {
  window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone, title, message } }));
}

export default function MultiZernioConnections({ workspace }: { workspace: Workspace }) {
  const remoteConnections = workspace.publishing.connections ?? EMPTY_CONNECTIONS;
  const [draftOverrides, setDraftOverrides] = useState<Record<string, Partial<ConnectionDraft>>>({});
  const drafts = useMemo(
    () => createDrafts(remoteConnections).map((draft) => ({ ...draft, ...draftOverrides[draft.id] })),
    [remoteConnections, draftOverrides],
  );
  const refreshPublishing = workspace.refreshPublishing;

  useEffect(() => {
    const timer = window.setInterval(() => {
      void refreshPublishing().catch(() => undefined);
    }, 60_000);
    return () => window.clearInterval(timer);
  }, [refreshPublishing]);
  const [savingSlots, setSavingSlots] = useState<string[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshingSlots, setRefreshingSlots] = useState<string[]>([]);
  const [disconnecting, setDisconnecting] = useState<string[]>([]);
  const [postingDrafts, setPostingDrafts] = useState<Record<string, boolean>>({});

  const accountGroups = useMemo(() => {
    const groups = new Map<string, PublishingAccount[]>();
    for (const account of workspace.accounts) {
      const id = account.connection_id || "";
      if (!id) continue;
      groups.set(id, [...(groups.get(id) || []), account]);
    }
    return groups;
  }, [workspace.accounts]);

  const postingEnabled = (account: PublishingAccount) => {
    const key = (account.connection_id || "") + ":" + account.id;
    return Object.prototype.hasOwnProperty.call(postingDrafts, key)
      ? postingDrafts[key]
      : Boolean(account.posting_enabled);
  };
  const connectedCount = workspace.accounts.filter((account) =>
    account.is_active !== false && account.provider_enabled !== false,
  ).length;
  const postingCount = workspace.accounts.filter((account) =>
    postingEnabled(account) && account.is_active !== false && account.provider_enabled !== false,
  ).length;

  const updateDraft = (id: string, patch: Partial<ConnectionDraft>) => {
    setDraftOverrides((current) => ({
      ...current,
      [id]: { ...current[id], ...patch },
    }));
  };

  const saveConnection = async (item: ConnectionDraft) => {
    const savedConnection = remoteConnections.find((connection) => connection.id === item.id);
    if (!savedConnection?.api_key_set && !item.apiKey.trim()) {
      showToast("error", "Add an API key first", "Enter a Zernio API key for " + item.label + ", then save this connection.");
      return;
    }
    if (savingSlots.length) return;

    setSavingSlots((items) => items.concat(item.id));
    try {
      const connections = buildZernioConnectionSavePayload({
        drafts,
        savedConnections: remoteConnections,
        accountsByConnection: accountGroups,
        postingSelections: postingDrafts,
        targetConnectionId: item.id,
      });
      const result = await workspace.savePublishing({
        connections,
        auto_post: Boolean(workspace.publishing.auto_post),
        schedule_minutes: Number(workspace.publishing.schedule_minutes || 0),
        visibility: workspace.publishing.visibility || "public",
      });
      setDraftOverrides((current) => {
        const next = { ...current };
        delete next[item.id];
        return next;
      });
      setPostingDrafts((current) => Object.fromEntries(
        Object.entries(current).filter(([key]) => !key.startsWith(item.id + ":")),
      ));
      const updated = result.connections?.find((connection) => connection.id === item.id);
      const discoveredCount = updated?.accounts?.length ?? 0;
      showToast(
        "success",
        item.label + " saved",
        discoveredCount + " account(s) returned for this API key. Other connection keys and account selections were kept separate.",
      );
    } catch (error) {
      showToast("error", "Could not save " + item.label, error instanceof Error ? error.message : "Check this API key and try again.");
    } finally {
      setSavingSlots((items) => items.filter((id) => id !== item.id));
    }
  };

  const refreshAccounts = async (connectionId?: string) => {
    if (connectionId) setRefreshingSlots((items) => items.concat(connectionId));
    else setRefreshing(true);
    try {
      const accounts = await workspace.fetchAccounts(connectionId);
      const scope = connectionId ? drafts.find((item) => item.id === connectionId)?.label || "Connection" : "All connections";
      showToast("success", "Account discovery complete", `${scope}: found ${accounts.length} supported social account(s).`);
    } catch (error) {
      showToast("error", "Account discovery failed", error instanceof Error ? error.message : "Zernio could not return connected accounts.");
    } finally {
      if (connectionId) setRefreshingSlots((items) => items.filter((item) => item !== connectionId));
      else setRefreshing(false);
    }
  };

  const togglePosting = (account: PublishingAccount, enabled: boolean) => {
    const connectionId = account.connection_id || "";
    if (!connectionId) return;
    const key = connectionId + ":" + account.id;
    setPostingDrafts((current) => ({ ...current, [key]: enabled }));
  };

  const removeConnection = async (item: ConnectionDraft) => {
    const isSaved = remoteConnections.some((connection) => connection.id === item.id && connection.api_key_set);
    if (!isSaved) {
      updateDraft(item.id, { apiKey: "" });
      return;
    }

    setDisconnecting((items) => items.concat(item.id));
    try {
      await workspace.disconnectPublishingConnection(item.id);
      setDraftOverrides((current) => {
        const next = { ...current };
        delete next[item.id];
        return next;
      });
      setPostingDrafts((current) => Object.fromEntries(
        Object.entries(current).filter(([key]) => !key.startsWith(item.id + ":")),
      ));
      showToast("success", "Zernio disconnected", `${item.label}: saved key and discovered accounts removed from this PC.`);
    } catch (error) {
      showToast("error", "Could not disconnect Zernio", error instanceof Error ? error.message : "The connection could not be removed.");
    } finally {
      setDisconnecting((items) => items.filter((id) => id !== item.id));
    }
  };

  const visibleDrafts = drafts;

  return (
    <section className="zernio-multi panel">
      <div className="panel-heading">
        <div>
          <h2>Zernio connections</h2>
          <p>Each card has its own API key, account list, and Save action. A card can only discover and publish to accounts returned by its own Zernio key.</p>
        </div>
        <div className="zernio-connection-actions">
          <button className="button button-secondary button-small" type="button" onClick={() => void refreshAccounts()} disabled={refreshing || !remoteConnections.length || savingSlots.length > 0}>
            <RefreshCw size={14} className={refreshing ? "zernio-spin" : ""} />{refreshing ? "Checking…" : "Check all accounts"}
          </button>
        </div>
      </div>

      <div className="zernio-capacity-strip">
        <span><strong>{remoteConnections.length} / 5</strong> configured connections</span>
        <span><strong>{connectedCount}</strong> connected accounts</span>
        <span><strong>{postingCount}</strong> enabled for posting</span>
      </div>
      <div className="zernio-workspace-warning" role="note">
        <AlertCircle size={15} />
        <span><strong>Zernio controls the limits.</strong> Request allowance is shared across all API keys in the same Zernio billing workspace. Zernio exposes the API user identity, not a stable billing-workspace ID, so different keys cannot be confirmed as independent workspaces. StreamSnip never treats API-key slots as separate request budgets.
        {remoteConnections.some((connection) => connection.identity_shared) ? " Some saved keys also identify the same API user." : ""}</span>
      </div>

      <div className="zernio-connection-grid">
        {visibleDrafts.map((draft) => {
          const index = draft.slotNumber - 1;
          const accounts = accountGroups.get(draft.id) || [];
          const savedConnection = remoteConnections.find((item) => item.id === draft.id);
          const isSaved = Boolean(draft.saved && savedConnection?.api_key_set);
          const isSaving = savingSlots.includes(draft.id);
          const isChecking = refreshingSlots.includes(draft.id);
          const hasPendingSave = isSaved || Boolean(draft.apiKey.trim());
          return (
            <div className="zernio-connection-card" key={draft.id}>
              <div className="zernio-connection-head">
                <div>
                  <span className="zernio-slot-label">API CONNECTION {index + 1}</span>
                  <div className="zernio-connection-title">
                    <strong>{draft.label || `Connection ${index + 1}`}</strong>
                    {isSaved ? <span className="zernio-connection-state is-connected"><CheckCircle2 size={12} />Connected</span> : <span className="zernio-connection-state">Not connected</span>}
                    {isSaved && savedConnection?.identity_shared ? <span className="zernio-identity-state is-shared">Same API user</span> : null}
                    {isSaved && savedConnection?.identity_verified && !savedConnection.identity_shared ? <span className="zernio-identity-state">API user identified</span> : null}
                    {isSaved && !savedConnection?.identity_verified ? <span className="zernio-identity-state is-unverified">API user unverified</span> : null}
                  </div>
                </div>
                <div className="zernio-slot-actions">
                  {isSaved ? (
                    <button
                      type="button"
                      className="button button-secondary button-small zernio-disconnect"
                      onClick={() => void removeConnection(draft)}
                      disabled={disconnecting.includes(draft.id) || Boolean(workspace.publishing.publishing_active) || savingSlots.length > 0}
                      aria-label={"Disconnect " + draft.label}
                    >
                      <Trash2 size={13} />{disconnecting.includes(draft.id) ? "Disconnecting" : "Disconnect"}
                    </button>
                  ) : draft.apiKey ? (
                    <button type="button" className="button button-secondary button-small" onClick={() => void removeConnection(draft)}>
                      Clear key
                    </button>
                  ) : null}
                </div>
              </div>

              <label className="zernio-field">
                <span>Connection label</span>
                <input value={draft.label} maxLength={80} onChange={(event) => updateDraft(draft.id, { label: event.target.value })} placeholder={`Zernio API connection ${index + 1}`} />
              </label>
              <label className="zernio-field">
                <span>Zernio API key</span>
                <input type="password" autoComplete="new-password" value={draft.apiKey}
                  onChange={(event) => updateDraft(draft.id, { apiKey: event.target.value })}
                  placeholder={isSaved ? "Key saved · paste to replace" : "Paste Zernio API key"} />
              </label>

              <div className="zernio-card-actions">
                <button
                  type="button"
                  className="button button-primary button-small"
                  onClick={() => void saveConnection(draft)}
                  disabled={!hasPendingSave || savingSlots.length > 0 || Boolean(workspace.publishing.publishing_active)}
                >
                  <Save size={14} />{isSaving ? "Saving…" : "Save connection"}
                </button>
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => void refreshAccounts(draft.id)}
                  disabled={!isSaved || isChecking || savingSlots.length > 0}
                  title={isSaved ? "Check accounts returned by this API key only" : "Save this API key before checking its accounts"}
                >
                  <RefreshCw size={14} className={isChecking ? "zernio-spin" : ""} />
                  {isChecking ? "Checking…" : "Check for accounts"}
                </button>
              </div>

              {accounts.length && isSaved ? (
                <div className="zernio-account-section">
                  <div className="zernio-account-heading"><strong>Discovered accounts</strong><span>{accounts.length} found</span></div>
                  {accounts.map((account) => {
                    const platform = platformDetails[account.platform];
                    if (!platform) return null;
                    const Icon = platform.icon;
                    const ref = (account.connection_id || draft.id) + ":" + account.id;
                    const unavailable = account.is_active === false || account.provider_enabled === false;
                    const enabled = postingEnabled(account);
                    const disabled = unavailable || savingSlots.length > 0;
                    return (
                      <div className={"zernio-account-row" + (enabled ? " is-enabled" : "")} key={ref}>
                        <span className={"zernio-platform-icon zernio-" + account.platform}><Icon size={15} /></span>
                        <span className="zernio-account-identity">
                          <strong>{accountHandle(account)}</strong>
                          <small>{platform.label}{account.profile_name ? " · " + account.profile_name : ""}</small>
                        </span>
                        <span className="zernio-account-state">
                          {account.rate_limited ? <span className="zernio-warning" title={account.rate_limit_until ? "Paused by Zernio. Posting can resume after " + new Date(account.rate_limit_until * 1000).toLocaleString() + ". " + (account.last_error || "") : account.last_error || "Zernio reported a rate limit."}>Paused · limit</span> : null}
                          {account.is_over_limit ? <span className="zernio-warning" title="Zernio reports this profile is over its plan limit.">Plan limit</span> : null}
                          {unavailable ? <span className="zernio-muted">Disconnected</span> : null}
                        </span>
                        <label className="zernio-switch" title={disabled ? "This account is not available for posting." : enabled ? "Turn posting off for this account, then save this connection" : "Turn posting on for this account, then save this connection"}>
                          <input type="checkbox" aria-label={(enabled ? "Disable" : "Enable") + " posting for " + accountHandle(account) + " on " + platform.label} checked={enabled} disabled={disabled}
                            onChange={(event) => togglePosting(account, event.target.checked)} />
                          <span />
                        </label>
                      </div>
                    );
                  })}
                  {accounts.some((account) => account.rate_limited && account.last_error) ? (
                    <p className="zernio-account-note"><AlertCircle size={13} />Zernio limited this account, so only this destination is paused. Change the switch and save this card to store the destination selection; when Zernio supplies a reset time, StreamSnip follows it.</p>
                  ) : null}
                </div>
              ) : isSaved ? (
                <div className="zernio-empty-accounts">No supported accounts returned for this API key yet. Check for accounts again after connecting profiles in Zernio.</div>
              ) : (
                <div className="zernio-empty-accounts">Add an API key, then save this card and check for accounts.</div>
              )}
            </div>
          );
        })}
      </div>

      <div className="zernio-footer-note">
        Zernio and the connected social platforms determine account availability and posting limits. StreamSnip does not add its own account quotas.
      </div>
    </section>
  );
}
