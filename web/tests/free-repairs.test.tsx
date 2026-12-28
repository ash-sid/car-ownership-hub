// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach, describe, expect, it } from "vitest";
import { FreeRepairs } from "@/components/FreeRepairs";
import { OtherBulletins } from "@/components/OtherBulletins";
import type { Communication } from "@/lib/types";

afterEach(cleanup);

const q50: Communication = {
  nhtsa_id: 11014069,
  document_id: "P4A05, P4A06",
  kind: "extension",
  kind_source: "text",
  excerpt: "INFINITI is conducting a warranty extension to Full Useful Life of 10 years or 120,000 miles.",
  communicated_on: "2025-02-04",
  added_on: "2025-02-10",
  components: "ENGINE",
  record_url: "https://static.nhtsa.gov/odi/tsbs/2025/MC-11014069-0001.pdf",
  search_url: "https://www.nhtsa.gov/search?q=P4A05%2C%20P4A06",
};

const make = (n: number, extra: Partial<Communication> = {}): Communication => ({
  ...q50,
  nhtsa_id: n,
  document_id: `DOC-${n}`,
  excerpt: `Program number ${n}`,
  ...extra,
});

describe("FreeRepairs", () => {
  it("renders nothing when there are no programs", () => {
    const { container } = render(<FreeRepairs items={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says a wording-derived extension only may be one", () => {
    render(<FreeRepairs items={[q50]} />);
    expect(screen.getByText("May be a warranty extension")).toBeInTheDocument();
    expect(screen.queryByText("Warranty extension")).not.toBeInTheDocument();
  });

  it("labels programs NHTSA typed itself", () => {
    render(
      <FreeRepairs
        items={[make(1, { kind_source: "type" }), make(2, { kind: "campaign", kind_source: "type" })]}
      />,
    );
    expect(screen.getByText("Warranty extension")).toBeInTheDocument();
    expect(screen.getByText("Service campaign")).toBeInTheDocument();
  });

  it("shows the excerpt, the date, the links and what to do next", () => {
    render(<FreeRepairs items={[q50]} />);
    expect(screen.getByRole("heading", { name: "Possible free repairs" })).toBeInTheDocument();
    expect(screen.getByText(/Full Useful Life of 10 years/)).toBeInTheDocument();
    expect(screen.getByText(/2025-02-04/)).toBeInTheDocument();
    const pdf = screen.getByRole("link", { name: /NHTSA's copy/ });
    expect(pdf).toHaveAttribute("href", q50.record_url);
    expect(pdf).toHaveAttribute("target", "_blank");
    expect(within(pdf).getByText("(opens in a new tab)")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Search NHTSA/ })).toHaveAttribute("href", q50.search_url);
    expect(screen.getByText(/Ask a dealer to check your VIN/)).toBeInTheDocument();
    expect(screen.getByText(/Manufacturers file these with NHTSA/)).toBeInTheDocument();
  });

  it("shows the first five and tucks the rest behind a button", () => {
    render(<FreeRepairs items={Array.from({ length: 8 }, (_, i) => make(i + 1))} />);
    const more = screen.getByText(/Show 3 more/).closest("details");
    expect(more).not.toHaveAttribute("open");
    expect(within(more as HTMLElement).getByText("Program number 8")).toBeInTheDocument();
    expect(screen.getByText("Program number 5").closest("details")).toBeNull();
  });

  it("does not offer a button for five or fewer", () => {
    render(<FreeRepairs items={Array.from({ length: 5 }, (_, i) => make(i + 1))} />);
    expect(screen.queryByText(/more/)).not.toBeInTheDocument();
  });
});

describe("OtherBulletins", () => {
  it("renders nothing when there are none", () => {
    const { container } = render(<OtherBulletins data={{ total: 0, by_component: [] }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the total and the systems inside a collapsed details", () => {
    render(
      <OtherBulletins
        data={{
          total: 194,
          by_component: [
            { component: "Electrical System", count: 72 },
            { component: "Engine", count: 15 },
          ],
        }}
      />,
    );
    const details = screen.getByText(/Other bulletins from the manufacturer/).closest("details");
    expect(details).not.toHaveAttribute("open");
    expect(screen.getByText(/194 repair bulletins/)).toBeInTheDocument();
    expect(screen.getByText("Electrical System")).toBeInTheDocument();
    expect(screen.getByText("72")).toBeInTheDocument();
  });

  it("uses the singular for one bulletin", () => {
    render(<OtherBulletins data={{ total: 1, by_component: [{ component: "Engine", count: 1 }] }} />);
    expect(screen.getByText(/1 repair bulletin\b/)).toBeInTheDocument();
  });
});
