import { parseSse, withQuery } from "@pineflow/api-client";
import { describe, expect, it } from "vitest";
import { dateTime, diffLines, label, money, percent, price, signedMoney, statusTone, toCsv } from "@/lib/format";
import { rangeBounds } from "@/stores/ui";

describe("number formatting", () => {
  it("always shows a sign on profit and loss", () => {
    expect(signedMoney("1234.5")).toBe("+1,234.50");
    expect(signedMoney("-0.5", "USDT")).toBe("\u22120.50 USDT");
    expect(signedMoney("0")).toBe("0.00");
  });

  it("shows missing values as a dash, not as zero", () => {
    expect([money(null), price(null), percent(undefined)]).toEqual(["–", "–", "–"]);
  });

  it("keeps small prices readable", () => {
    expect(price("0.00012345")).toBe("0.000123");
    expect(price("90000")).toBe("90,000.00");
  });
});

describe("labels and dates", () => {
  it("turns codes into words and tones", () => {
    expect(label("STOP_LOSS")).toBe("Stop loss");
    expect(statusTone("EXECUTED")).toBe("positive");
    expect(statusTone("SOMETHING_NEW")).toBe("neutral");
  });

  it("shows times in the chosen timezone", () => {
    expect(dateTime("2026-01-01T00:00:00Z", "UTC")).toContain("00:00:00");
    expect(dateTime("2026-01-01T00:00:00Z", "Asia/Colombo")).toContain("05:30:00");
  });
});

describe("CSV export", () => {
  it("neutralises formulas but keeps negative numbers", () => {
    expect(toCsv(["a"], [["=1+1"], ["-5.2"], ["-cmd"], ['say "hi"'], [null]])).toBe(
      ['"a"', `"'=1+1"`, '"-5.2"', `"'-cmd"`, '"say ""hi"""', '""'].join("\r\n"),
    );
  });
});

describe("version comparison", () => {
  it("reports changed lines as removed and added", () => {
    expect(diffLines("a\nb\nc", "a\nx\nc").map((line) => `${line.kind}:${line.text}`)).toEqual(["same:a", "removed:b", "added:x", "same:c"]);
  });
});

describe("date ranges", () => {
  it("includes the whole last day of a custom range", () => {
    const { since, until } = rangeBounds("custom", "2026-03-01", "2026-03-02");
    expect(Date.parse(until!) - Date.parse(since!)).toBe(2 * 24 * 60 * 60 * 1000);
  });

  it("leaves all time open", () => expect(rangeBounds("all", "", "")).toEqual({}));
});

describe("API client", () => {
  it("drops empty filters from the URL", () => {
    expect(withQuery("/trades", { mode: "PAPER", strategy_id: "", since: undefined, offset: 0 })).toBe("/trades?mode=PAPER&offset=0");
  });

  it("keeps an incomplete event for the next chunk", () => {
    const { events, rest } = parseSse('event: delta\ndata: {"text":"a"}\n\nevent: del');
    expect(events).toEqual([{ event: "delta", data: '{"text":"a"}' }]);
    expect(rest).toBe("event: del");
  });
});
