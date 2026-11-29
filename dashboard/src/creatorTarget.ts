export function creatorTargetKey(value: string): string {
  const target = String(value || "").trim();
  if (!target) return "";
  try {
    const url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(target) ? target : "https://" + target);
    let host = url.hostname.toLowerCase().replace(/^www\./, "");
    if (host.startsWith("m.") && host.endsWith("youtube.com")) host = host.slice(2);
    const segments = url.pathname.split("/").filter(Boolean).map((part) => decodeURIComponent(part));

    if (host === "twitch.tv" || host.endsWith(".twitch.tv")) {
      if (segments.at(-1)?.toLowerCase() === "live") segments.pop();
      return "twitch:" + segments.map((part) => part.toLowerCase()).join("/");
    }

    if (host === "youtu.be") return "youtube:video:" + (segments[0] || "");

    if (host === "youtube.com" || host.endsWith(".youtube.com")) {
      if (segments[0]?.toLowerCase() === "watch") {
        const videoId = url.searchParams.get("v");
        if (videoId) return "youtube:video:" + videoId;
      }
      const route = segments[0]?.toLowerCase();
      if (route && ["live", "embed", "shorts", "v"].includes(route)) {
        return "youtube:video:" + (segments[1] || "");
      }
      if (segments[0]?.startsWith("@")) {
        return "youtube:channel:" + segments[0].toLowerCase();
      }
      if (route && ["channel", "c", "user"].includes(route)) {
        if (segments.at(-1)?.toLowerCase() === "live") segments.pop();
        const id = segments[1] || "";
        return "youtube:channel:" + route + ":" + (route === "channel" ? id : id.toLowerCase());
      }
      return "youtube:url:" + segments.join("/").toLowerCase();
    }

    return host + "/" + segments.join("/").toLowerCase();
  } catch {
    return target.replace(/\/+$/, "").toLowerCase();
  }
}
