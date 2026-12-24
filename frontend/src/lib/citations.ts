import type { CitationResponse } from "../types/api";

// Matches both ASCII [C1] and fullwidth lenticular brackets 【C1】 emitted by some models.
const CITATION_PATTERN = /[[【](C\d+)[\]】]/g;

export type AnswerSegment =
  | { type: "text"; value: string }
  | { type: "citation"; id: string };

export function parseCitationSegments(text: string): AnswerSegment[] {
  const segments: AnswerSegment[] = [];
  let lastIndex = 0;
  CITATION_PATTERN.lastIndex = 0;

  let match: RegExpExecArray | null;
  while ((match = CITATION_PATTERN.exec(text)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ type: "text", value: text.slice(lastIndex, match.index) });
    }
    segments.push({ type: "citation", id: match[1] });
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    segments.push({ type: "text", value: text.slice(lastIndex) });
  }
  return segments;
}

export function buildCitationLookup(
  citations: CitationResponse[]
): Map<string, CitationResponse> {
  const map = new Map<string, CitationResponse>();
  for (const c of citations) {
    map.set(c.citation_id, c);
  }
  return map;
}

/**
 * Replaces citation tags like [C1] or 【C1】 with inline markdown links
 * using a custom scheme `citation://C1` so ReactMarkdown can render them
 * as interactive buttons safely without raw HTML injection.
 */
export function linkifyCitations(text: string): string {
  return text.replace(CITATION_PATTERN, (_full, id: string) => `[${id}](citation://${id})`);
}
