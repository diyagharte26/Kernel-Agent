/* The model list of the provider form: which models to offer, and when it is worth asking the endpoint for them. */

// Offered before the endpoint has been asked, so the form is usable without a key.
export const SUGGESTED: Record<string, string[]> = {
  anthropic: ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"],
};

// Endpoints that answer nothing without a key: asking them before one is entered only produces an error.
const NEEDS_KEY = /^https:\/\/api\.(anthropic|openai)\.com(\/|$)/i;

export function endpointOf(kind: string, baseUrl: string): string {
  return baseUrl.trim() || (kind === "anthropic" ? "https://api.anthropic.com" : "");
}

/* Whether the form should ask the endpoint for its models now. */
export function canList(kind: string, baseUrl: string, hasKey: boolean): boolean {
  const url = endpointOf(kind, baseUrl);
  if (!/^https?:\/\/[^/\s?#]+/i.test(url)) return false;
  return hasKey || !NEEDS_KEY.test(url);
}

/* What the dropdown shows: the endpoint's list once there is one, the suggestions before, and always the model
   already chosen, so editing a provider never loses it. */
export function modelOptions(listed: string[], kind: string, current: string): string[] {
  const base = listed.length ? listed : SUGGESTED[kind] ?? [];
  const chosen = current.trim();
  return chosen && !base.includes(chosen) ? [chosen, ...base] : base;
}

export function listError(error: string): string {
  if (/HTTP 40[13]\b/.test(error)) return "The endpoint refused the API key, so its models cannot be listed";
  if (/HTTP 404\b/.test(error)) return "This endpoint does not list its models: type the model id instead";
  const short = error.length > 160 ? `${error.slice(0, 160)}…` : error;
  return `The models could not be listed (${short})`;
}
