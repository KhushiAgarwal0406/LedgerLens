import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api, ApiError, qs } from "../api/client";
import { ShapWaterfall } from "../components/ShapWaterfall";
import { ErrorState, LabelChip, Pager, RiskBadge } from "../components/ui";
import { fmtDuration, fmtMoney, fmtPct, riskBand, riskColor } from "../lib/format";
import { explanation } from "./fixtures";
import { mockApi } from "./utils";

describe("format helpers", () => {
  it("formats money, percentages and durations", () => {
    expect(fmtMoney(1234.5)).toBe("$1,234.50");
    expect(fmtMoney(60_620_000, true)).toBe("$60.62M");
    expect(fmtMoney(null)).toBe("—");
    expect(fmtPct(0.1234)).toBe("12.3%");
    expect(fmtDuration(1800)).toBe("30 min");
    expect(fmtDuration(3 * 86400)).toBe("3.0 days");
  });
  it("bands risk relative to the model threshold", () => {
    expect(riskBand(0.1, 0.3)).toBe("low");
    expect(riskBand(0.2, 0.3)).toBe("elevated");
    expect(riskBand(0.35, 0.3)).toBe("high");
    expect(riskBand(0.95, 0.3)).toBe("critical");
  });
  it("maps scores to a clamped colour scale", () => {
    expect(riskColor(-1)).toBe(riskColor(0));
    expect(riskColor(2)).toBe("rgb(238,77,107)");
  });
});

describe("api client", () => {
  it("drops empty query params", () => {
    expect(qs({ a: 1, b: "", c: undefined, d: null, e: false })).toBe("?a=1&e=false");
  });
  it("raises ApiError with the server envelope", async () => {
    mockApi({ "/boom": () => new Response(JSON.stringify({ error: { code: "dataset_not_loaded", message: "nope", details: { hint: "x" } } }), { status: 404 }) });
    const err = await api("/boom").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 404, code: "dataset_not_loaded", message: "nope" });
  });
  it("reports a network failure clearly", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api("/x")).rejects.toMatchObject({ code: "network_error" });
  });
});

describe("ui components", () => {
  it("RiskBadge shows the score", () => {
    render(<RiskBadge score={0.734} threshold={0.3} />);
    expect(screen.getByText("73.4%")).toBeInTheDocument();
  });
  it("LabelChip distinguishes ground truth values", () => {
    render(<><LabelChip label={1} /><LabelChip label={0} /><LabelChip label={-1} /></>);
    expect(screen.getByText("Illicit")).toBeInTheDocument();
    expect(screen.getByText("Licit")).toBeInTheDocument();
    expect(screen.getByText("Unknown")).toBeInTheDocument();
  });
  it("Pager pages and disables at the edges", async () => {
    const onPage = vi.fn();
    render(<Pager page={1} pageSize={50} total={120} onPage={onPage} />);
    expect(screen.getByText("1–50 of 120")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onPage).toHaveBeenCalledWith(2);
  });
  it("ErrorState shows the server hint", () => {
    render(<ErrorState error={new ApiError(404, "dataset_not_loaded", "Dataset 'elliptic' is not loaded", { hint: "python -m scripts.bootstrap" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("python -m scripts.bootstrap");
  });
  it("ShapWaterfall adds up from base value to model output", () => {
    render(<ShapWaterfall base={0.5} contributions={explanation.contributions} space="probability" top={2} />);
    expect(screen.getByText("50.0%")).toBeInTheDocument(); // base
    expect(screen.getByText("75.0%")).toBeInTheDocument(); // 0.5 + 0.2 + 0.1 - 0.05
    expect(screen.getByText("1 other features")).toBeInTheDocument();
    expect(screen.getByText("+20.00")).toBeInTheDocument();
  });
  it("ShapWaterfall converts log-odds output to a probability", () => {
    render(<ShapWaterfall base={0} contributions={[{ ...explanation.contributions[0], shap: Math.log(3) }]} space="log_odds" />);
    expect(screen.getByText("75.0%")).toBeInTheDocument();
  });
});
