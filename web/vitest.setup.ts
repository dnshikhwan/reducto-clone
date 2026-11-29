import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom lacks what recharts and Radix ask the browser for
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Element.prototype.hasPointerCapture ??= () => false;
Element.prototype.releasePointerCapture ??= () => {};
Element.prototype.scrollIntoView ??= () => {};
// a chart draws nothing in a box of no size, which is what jsdom reports for every element
const measure = Element.prototype.getBoundingClientRect;
Element.prototype.getBoundingClientRect = function () {
  return this.classList.contains("recharts-responsive-container")
    ? new DOMRect(0, 0, 800, 300)
    : measure.call(this);
};

afterEach(() => {
  cleanup();
});
