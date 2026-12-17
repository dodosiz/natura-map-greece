import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ThemeControl from "./ThemeControl";

describe("theme preference", () => {
  let matches: boolean;
  let listeners: Set<() => void>;

  beforeEach(() => {
    localStorage.clear();
    matches = false;
    listeners = new Set();
    vi.stubGlobal("matchMedia", () => ({
      get matches() { return matches; },
      addEventListener: (_event: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_event: string, listener: () => void) => listeners.delete(listener),
    }));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete document.documentElement.dataset.theme;
  });

  it("follows system changes in default mode, including when returning from an override", () => {
    render(<ThemeControl language="en" />);
    const select = screen.getByRole("combobox", { name: "Theme" });
    expect(select).toHaveValue("default");
    expect(document.documentElement).toHaveAttribute("data-theme", "light");

    act(() => { matches = true; listeners.forEach((listener) => listener()); });
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    fireEvent.change(select, { target: { value: "light" } });
    act(() => { matches = false; listeners.forEach((listener) => listener()); });
    act(() => { matches = true; listeners.forEach((listener) => listener()); });
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
    fireEvent.change(select, { target: { value: "default" } });
    expect(localStorage.getItem("theme")).toBe("default");
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });

  it("persists an explicit choice and restores it on a later visit", () => {
    const { unmount } = render(<ThemeControl language="en" />);
    fireEvent.change(screen.getByRole("combobox", { name: "Theme" }), { target: { value: "dark" } });
    expect(localStorage.getItem("theme")).toBe("dark");
    unmount();
    render(<ThemeControl language="el" />);
    expect(screen.getByRole("combobox", { name: "Θέμα" })).toHaveValue("dark");
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });

  it("treats an invalid saved value as the system default", () => {
    localStorage.setItem("theme", "invalid");
    render(<ThemeControl language="en" />);
    expect(screen.getByRole("combobox", { name: "Theme" })).toHaveValue("default");
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
  });
});
