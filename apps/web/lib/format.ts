/** Display helpers. API amounts are decimal strings; they become numbers only here, never for arithmetic. */

const MINUS = "\u2212";

function group(value: number, minimum: number, maximum: number): string {
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: minimum, maximumFractionDigits: maximum }).format(value);
}

export function money(value: string | null | undefined, currency?: string): string {
  if (value === null || value === undefined) return "–";
  const amount = Number(value);
  const text = `${amount < 0 ? MINUS : ""}${group(Math.abs(amount), 2, 2)}`;
  return currency ? `${text} ${currency}` : text;
}

/** Always carries a sign, so profit and loss never depend on color alone. */
export function signedMoney(value: string, currency?: string): string {
  const text = money(value, currency);
  return Number(value) > 0 ? `+${text}` : text;
}

export function price(value: string | null | undefined): string {
  if (value === null || value === undefined) return "–";
  const amount = Number(value);
  return group(amount, 2, Math.abs(amount) >= 100 ? 2 : 6);
}

export const quantity = (value: string) => group(Number(value), 0, 6);

export function percent(value: string | null | undefined, signed = false): string {
  if (value === null || value === undefined) return "–";
  const amount = Number(value);
  const sign = amount < 0 ? MINUS : signed && amount > 0 ? "+" : "";
  return `${sign}${group(Math.abs(amount), 2, 2)}%`;
}

export function dateTime(value: string | null | undefined, timeZone: string): string {
  if (!value) return "–";
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "medium", timeZone }).format(new Date(value));
}

/** "STOP_LOSS" becomes "Stop loss". */
export function label(code: string): string {
  const text = code.replaceAll("_", " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export type Tone = "neutral" | "info" | "positive" | "negative" | "warning";

const TONES: Record<Tone, string[]> = {
  positive: ["ACTIVE", "EXECUTED", "FILLED", "READY", "USER_CONFIRMED_COMPILED"],
  negative: ["REJECTED", "FAILED", "ERROR", "STATIC_CHECK_FAILED"],
  warning: ["PAUSED", "VALIDATION_REQUIRED", "TRADINGVIEW_VERIFICATION_REQUIRED", "RECONCILIATION_REQUIRED", "DUPLICATE"],
  info: ["QUEUED", "PROCESSING", "VALIDATED", "RECEIVED", "OPEN", "GENERATED", "PARTIALLY_FILLED"],
  neutral: [],
};

export function statusTone(status: string): Tone {
  return (Object.keys(TONES) as Tone[]).find((tone) => TONES[tone].includes(status)) ?? "neutral";
}

/** Prefix cells a spreadsheet would run as a formula, and quote everything. */
export function toCsv(headers: string[], rows: (string | number | null)[][]): string {
  const cell = (value: string | number | null) => {
    let text = String(value ?? "");
    if (/^[=+@\t\r]/.test(text) || (text.startsWith("-") && Number.isNaN(Number(text)))) text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  return [headers, ...rows].map((row) => row.map(cell).join(",")).join("\r\n");
}

export interface DiffLine { kind: "same" | "added" | "removed"; text: string }

/** Line diff by longest common subsequence. Scripts are at most a few hundred lines. */
export function diffLines(before: string, after: string): DiffLine[] {
  const a = before.split("\n");
  const b = after.split("\n");
  const table = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1));
  const at = (i: number, j: number) => table[i]?.[j] ?? 0;
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      table[i]![j] = a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));
    }
  }
  const result: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      result.push({ kind: "same", text: a[i]! });
      i++;
      j++;
    } else if (i < a.length && (j >= b.length || at(i + 1, j) >= at(i, j + 1))) {
      result.push({ kind: "removed", text: a[i++]! });
    } else {
      result.push({ kind: "added", text: b[j++]! });
    }
  }
  return result;
}
