import "@testing-library/jest-dom/vitest";
import {afterEach, vi} from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: vi.fn(() => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
  })),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
