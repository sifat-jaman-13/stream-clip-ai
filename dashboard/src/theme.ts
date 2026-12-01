export const themes = [
  { id: "studio-dark", name: "Studio Dark", description: "Default · signal red", colors: ["#0f0f0f", "#181818", "#aaaaaa", "#ff0033"] },
  { id: "odysseus-dark", name: "Odysseus", description: "Graphite · arctic cyan · coral", colors: ["#282c34", "#1b2028", "#9cdef2", "#e06c75"] },
  { id: "studio-light", name: "Studio Light", description: "Porcelain surfaces · signal red", colors: ["#f3f5f8", "#ffffff", "#364b60", "#b42318"] },
  { id: "github", name: "GitHub Dark", description: "Repository slate · signal red", colors: ["#0d1117", "#161b22", "#8b949e", "#f85149"] },
  { id: "nord", name: "Nord", description: "Blue-gray · frost · cyan", colors: ["#2e3440", "#3b4252", "#eceff4", "#88c0d0"] },
  { id: "odysseus-paper", name: "Odysseus Paper", description: "Cool paper · navy · warm coral", colors: ["#edf0ec", "#fffefa", "#172631", "#ef6a42"] },
  { id: "ocean", name: "Ocean Depths", description: "Deep blue · sea glass · cyan", colors: ["#101c27", "#162635", "#9ab3c1", "#42b9cc"] },
  { id: "forest", name: "Forest Night", description: "Evergreen · moss · mint", colors: ["#111b17", "#182720", "#9cbaa4", "#83c99a"] },
  { id: "solarized", name: "Solarized Paper", description: "Warm parchment · forest ink · teal", colors: ["#f6f2e8", "#fffdf6", "#28383a", "#277a78"] },
  { id: "rose-graphite", name: "Rose Graphite", description: "Warm charcoal · muted rose", colors: ["#211c20", "#2c242a", "#c39dab", "#dd8ea4"] },
  { id: "ember", name: "Ember Studio", description: "Dark umber · copper · amber", colors: ["#1d1a16", "#28231d", "#bca588", "#e8a34b"] },
  { id: "slate", name: "Slate Studio", description: "Cool graphite · steel blue", colors: ["#20262d", "#272f38", "#aab7c2", "#8bb9d8"] },
] as const;

export type ThemeId = (typeof themes)[number]["id"];

const themeIds = new Set<string>(themes.map((theme) => theme.id));

const themeAliases: Record<string, ThemeId> = {
  light: "studio-light",
  studio: "studio-light",
  dark: "studio-dark",
  midnight: "studio-dark",
  graphite: "studio-dark",
  odyssey: "odysseus-dark",
  odysseus: "odysseus-dark",
  odysseas: "odysseus-paper",
  "odysseus-dark": "odysseus-dark",
  "odysseus-paper": "odysseus-paper",
};

export function resolveThemeId(value: unknown): ThemeId {
  const saved = String(value ?? "").trim().toLowerCase();
  const alias = themeAliases[saved];
  if (alias) return alias;
  return themeIds.has(saved) ? saved as ThemeId : "studio-dark";
}
