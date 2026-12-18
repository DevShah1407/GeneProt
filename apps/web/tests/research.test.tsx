import {render, screen} from "@testing-library/react";
import {describe, expect, it} from "vitest";

import ResearchPage from "@/app/research/page";
import {appendices, equations, figures, paperSections, paperTables} from "@/content/research";

describe("Research & Methods record", () => {
  it("covers the complete reviewed paper structure", () => {
    expect(paperSections).toHaveLength(10);
    expect(appendices.map((item) => item.letter)).toEqual(["A", "B", "C", "D", "E", "F"]);
    expect(figures).toHaveLength(5);
    expect(paperTables).toHaveLength(15);
    expect(equations.length).toBeGreaterThanOrEqual(3);
  });

  it("renders research boundaries, sources, equations, and historical CNN context", () => {
    render(<ResearchPage />);

    for (const section of paperSections) {
      expect(screen.getByRole("heading", {name: new RegExp(section.title, "i")})).toBeInTheDocument();
    }
    expect(screen.getByRole("heading", {name: /references/i})).toBeInTheDocument();
    expect(screen.getByRole("heading", {name: /acknowledgements/i})).toBeInTheDocument();
    expect(screen.getByText(/0\.6348/)).toBeInTheDocument();
    expect(screen.getByText(/historical weak-label experiment/i)).toBeInTheDocument();
    expect(screen.getAllByText(/provisional/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/not diagnostic/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/P\(X ≥ k\)/)).toBeInTheDocument();
  });

  it("identifies figures as descriptions or current accessible views, never recreated paper images", () => {
    render(<ResearchPage />);
    expect(screen.getAllByTestId("paper-figure")).toHaveLength(5);
    expect(screen.getAllByText(/archived figure description/i)).toHaveLength(4);
  });
});
