import { useLayoutEffect, useState } from "react";
import type { Language } from "./api";
import { TEXT } from "./i18n";

type Theme = "default" | "light" | "dark";
const STORAGE_KEY = "theme";

function readTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored === "light" || stored === "dark" ? stored : "default";
  } catch (error) {
    console.warn("Could not read the theme preference from local storage.", error);
    return "default";
  }
}

export default function ThemeControl({ language }: { language: Language }) {
  const [theme, setTheme] = useState<Theme>(readTheme);
  const text = TEXT[language];

  useLayoutEffect(() => {
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    const applyTheme = () => {
      document.documentElement.dataset.theme = theme === "default" ? (media?.matches ? "dark" : "light") : theme;
    };
    applyTheme();
    media?.addEventListener("change", applyTheme);
    return () => media?.removeEventListener("change", applyTheme);
  }, [theme]);

  const chooseTheme = (value: Theme) => {
    setTheme(value);
    try {
      window.localStorage.setItem(STORAGE_KEY, value);
    } catch (error) {
      console.warn("Could not save the theme preference to local storage.", error);
    }
  };

  return (
    <label className="theme-control">
      <span>{text.theme}</span>
      <select value={theme} onChange={(event) => {
        const value = event.target.value;
        if (value === "default" || value === "light" || value === "dark") chooseTheme(value);
      }}>
        <option value="default">{text.themeDefault}</option>
        <option value="light">{text.themeLight}</option>
        <option value="dark">{text.themeDark}</option>
      </select>
    </label>
  );
}
