// Term codes (docs/spec.md → Course data import → Term codes) and the current term
// (AI pipeline → Advisor flow), for the record form's term list.
//
// A code is CYYT: 1900 + 100·C + YY is the year the academic year ends; T is 2 Fall, 4 Spring,
// 6 Summer. Codes compare as strings in time order.

export type Season = "Fall" | "Spring" | "Summer";

export const SEASONS: Season[] = ["Fall", "Spring", "Summer"];

const DIGIT: Record<Season, string> = { Fall: "2", Spring: "4", Summer: "6" };
const SEASON_OF: Record<string, Season> = { "2": "Fall", "4": "Spring", "6": "Summer" };

/** The earliest and latest calendar years a four-digit code can hold. */
export const MIN_TERM_YEAR = 1899; // Fall 1899 is 0002
export const MAX_TERM_YEAR = 2899;

export function isTermCode(code: string): boolean {
  return /^\d{3}[246]$/.test(code);
}

/** null when the year can't be written as a four-digit code. */
export function makeTerm(season: Season, calendarYear: number): string | null {
  const endYear = season === "Fall" ? calendarYear + 1 : calendarYear;
  const n = endYear - 1900;
  if (!Number.isInteger(n) || n < 0 || n > 999) return null;
  return `${String(n).padStart(3, "0")}${DIGIT[season]}`;
}

export function parseTerm(code: string): { season: Season; year: number } | null {
  if (!isTermCode(code)) return null;
  const season = SEASON_OF[code[3]];
  const endYear = 1900 + Number(code.slice(0, 3));
  return { season, year: season === "Fall" ? endYear - 1 : endYear };
}

export function formatTerm(code: string): string {
  const parsed = parseTerm(code);
  return parsed ? `${parsed.season} ${parsed.year}` : code;
}

/** Spring Jan 1 – May 31, Summer Jun 1 – Aug 31, Fall Sep 1 – Dec 31, from the browser's date. */
export function currentTerm(today: Date = new Date()): string {
  const month = today.getMonth() + 1;
  const season: Season = month <= 5 ? "Spring" : month <= 8 ? "Summer" : "Fall";
  return makeTerm(season, today.getFullYear()) as string;
}

function previousTerm(code: string): string {
  const { season, year } = parseTerm(code) as { season: Season; year: number };
  if (season === "Spring") return makeTerm("Fall", year - 1) as string;
  if (season === "Summer") return makeTerm("Spring", year) as string;
  return makeTerm("Summer", year) as string;
}

export const RECENT_TERM_COUNT = 13; // the current term and the 12 before it

/** Newest first. */
export function recentTerms(today: Date = new Date()): string[] {
  const terms = [currentTerm(today)];
  while (terms.length < RECENT_TERM_COUNT) terms.push(previousTerm(terms[terms.length - 1]));
  return terms;
}

/** The term after this one: Spring → Summer → Fall → next Spring. */
export function nextTerm(code: string): string {
  const { season, year } = parseTerm(code) as { season: Season; year: number };
  if (season === "Spring") return makeTerm("Summer", year) as string;
  if (season === "Summer") return makeTerm("Fall", year) as string;
  return makeTerm("Spring", year + 1) as string;
}

/** The planner's *Add term* choices: the `count` terms after the current one, oldest first. */
export function upcomingTerms(count = 12, today: Date = new Date()): string[] {
  const terms: string[] = [];
  let term = currentTerm(today);
  while (terms.length < count) {
    term = nextTerm(term);
    terms.push(term);
  }
  return terms;
}
