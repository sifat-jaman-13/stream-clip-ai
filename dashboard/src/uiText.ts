const normalizedCount = (value: unknown): number => {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : 0;
};

export const creatorInitial = (name: unknown): string => {
  const firstCodePoint = Array.from(String(name ?? "").trim())[0];
  return firstCodePoint?.toUpperCase() || "C";
};

export const quantity = (
  value: unknown,
  singular: string,
  plural = singular + "s",
): string => {
  const amount = normalizedCount(value);
  const noun = new Intl.PluralRules("en").select(amount) === "one" ? singular : plural;
  return new Intl.NumberFormat().format(amount) + " " + noun;
};
