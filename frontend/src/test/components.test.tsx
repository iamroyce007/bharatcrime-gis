import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorState, LoadingBlock, Segmented } from "@/components/ui/primitives";
import { MetricToggle } from "@/components/filters/Filters";
import { ApiError } from "@/services/api";
import { useFilters } from "@/store/filters";

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <TooltipPrimitive.Provider>
        <MemoryRouter>{ui}</MemoryRouter>
      </TooltipPrimitive.Provider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("state components", () => {
  it("loading state is announced", () => {
    render(<LoadingBlock label="Loading boundaries" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading boundaries");
  });

  it("error state shows API message and retry for server errors", async () => {
    const retry = vi.fn();
    render(<ErrorState error={new ApiError(500, "boom")} onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("boom");
    await userEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(retry).toHaveBeenCalled();
  });

  it("422 'analysis unavailable' errors are not offered a retry", () => {
    render(<ErrorState error={new ApiError(422, "Population denominator unavailable")} onRetry={() => {}} />);
    expect(screen.queryByRole("button", { name: /retry/i })).toBeNull();
  });

  it("segmented control changes value", async () => {
    const onChange = vi.fn();
    render(<Segmented value="a" onChange={onChange} options={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} />);
    await userEvent.click(screen.getByRole("radio", { name: "B" }));
    expect(onChange).toHaveBeenCalledWith("b");
  });
});

describe("metric filter", () => {
  function mockApi(populationAvailable: boolean) {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.includes("/api/datasets")) return new Response(JSON.stringify([{ dataset_id: "d", name: "D", kind: "demo", coverage: {}, limitations: [], files: [] }]));
      if (url.includes("/api/summary")) return new Response(JSON.stringify({ dataset: { id: "d", name: "D", kind: "demo", notice: null }, warnings: [], data: { population_available: populationAvailable, years_available: [2020], latest_year_by_category: [] } }));
      return new Response("{}", { status: 404 });
    }));
  }

  it("disables the rate metric when no population denominator exists", async () => {
    mockApi(false);
    wrap(<MetricToggle />);
    await waitFor(() => expect(screen.getByRole("radio", { name: "Rate /100k" })).toBeDisabled());
  });

  it("selecting a metric updates the store", async () => {
    mockApi(true);
    useFilters.getState().reset();
    wrap(<MetricToggle />);
    await userEvent.click(screen.getByRole("radio", { name: "Count" }));
    expect(useFilters.getState().metric).toBe("count");
  });
});
