/**
 * CORPUS TERRAE · Monoline Architectural SVG Icon System (Zero-XSS)
 * 1.5px stroke · square linecap · miter linejoin (0px brand geometry).
 */

const SVG_NS = "http://www.w3.org/2000/svg";

const ICON_PATHS = {
  heart: [
    "M10 17.2 L3.4 10.8 C1.6 9.0 1.6 6.0 3.4 4.2 C5.1 2.5 7.9 2.7 9.5 4.4 L10 5.0 L10.5 4.4 C12.1 2.7 14.9 2.5 16.6 4.2 C18.4 6.0 18.4 9.0 16.6 10.8 Z",
  ],
  "heart-filled": [
    "M10 17.2 L3.4 10.8 C1.6 9.0 1.6 6.0 3.4 4.2 C5.1 2.5 7.9 2.7 9.5 4.4 L10 5.0 L10.5 4.4 C12.1 2.7 14.9 2.5 16.6 4.2 C18.4 6.0 18.4 9.0 16.6 10.8 Z",
  ],
  check: ["M4 10.5 L8.2 14.5 L16 5.5"],
  close: ["M4.5 4.5 L15.5 15.5", "M15.5 4.5 L4.5 15.5"],
  plus: ["M10 4.5 L10 15.5", "M4.5 10 L15.5 10"],
  "arrow-left": ["M15.5 10 L4.5 10", "M8.5 6 L4.5 10 L8.5 14"],
  "arrow-right": ["M4.5 10 L15.5 10", "M11.5 6 L15.5 10 L11.5 14"],
  "chevron-left": ["M12.5 4.5 L7 10 L12.5 15.5"],
  "chevron-right": ["M7.5 4.5 L13 10 L7.5 15.5"],
  maximize: [
    "M3.5 8 L3.5 3.5 L8 3.5",
    "M12 3.5 L16.5 3.5 L16.5 8",
    "M16.5 12 L16.5 16.5 L12 16.5",
    "M8 16.5 L3.5 16.5 L3.5 12",
  ],
  layers: [
    "M10 3.5 L17 7 L10 10.5 L3 7 Z",
    "M3 10.5 L10 14 L17 10.5",
    "M3 14 L10 17.5 L17 14",
  ],
  crosshair: [
    "M10 2.5 L10 6.5",
    "M10 13.5 L10 17.5",
    "M2.5 10 L6.5 10",
    "M13.5 10 L17.5 10",
    "M7.5 7.5 L12.5 7.5 L12.5 12.5 L7.5 12.5 Z",
  ],
  bag: [
    "M5.5 7 L14.5 7 L15.5 16.5 L4.5 16.5 Z",
    "M7.5 7 L7.5 5.2 C7.5 3.9 8.6 3 10 3 C11.4 3 12.5 3.9 12.5 5.2 L12.5 7",
  ],
  user: [
    "M10 4.5 C11.7 4.5 13 5.8 13 7.5 C13 9.2 11.7 10.5 10 10.5 C8.3 10.5 7 9.2 7 7.5 C7 5.8 8.3 4.5 10 4.5 Z",
    "M4.5 16.5 C4.5 13.8 7 12.2 10 12.2 C13 12.2 15.5 13.8 15.5 16.5",
  ],
  menu: [
    "M3 5.5 L17 5.5",
    "M3 10 L17 10",
    "M3 14.5 L17 14.5",
  ],
  link: [
    "M8.2 11.8 L11.8 8.2",
    "M10.5 6.5 L12.5 4.5 C13.9 3.1 16.1 3.1 17.5 4.5 C18.9 5.9 18.9 8.1 17.5 9.5 L15.5 11.5",
    "M9.5 13.5 L7.5 15.5 C6.1 16.9 3.9 16.9 2.5 15.5 C1.1 14.1 1.1 11.9 2.5 10.5 L4.5 8.5",
  ],
  ruler: [
    "M3 7.5 L17 7.5 L17 12.5 L3 12.5 Z",
    "M6.5 7.5 L6.5 10",
    "M10 7.5 L10 10.8",
    "M13.5 7.5 L13.5 10",
  ],
  package: [
    "M10 3 L16.5 6.5 L16.5 13.5 L10 17 L3.5 13.5 L3.5 6.5 Z",
    "M3.5 6.5 L10 10 L16.5 6.5",
    "M10 10 L10 17",
  ],
  history: [
    "M10 4.5 C13 4.5 15.5 7 15.5 10 C15.5 13 13 15.5 10 15.5 C7 15.5 4.5 13 4.5 10 C4.5 7 7 4.5 10 4.5 Z",
    "M10 7 L10 10 L12.5 11.5",
  ],
  edit: [
    "M4 16 L7.2 15.2 L15.8 6.6 L13.4 4.2 L4.8 12.8 Z",
    "M11.6 6 L14 8.4",
  ],
  lock: [
    "M5 9.5 L15 9.5 L15 16.5 L5 16.5 Z",
    "M7 9.5 L7 6.8 C7 5.1 8.3 3.8 10 3.8 C11.7 3.8 13 5.1 13 6.8 L13 9.5",
  ],
};

export function createIcon(name, size = 14) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", name === "heart-filled" ? "currentColor" : "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.5");
  svg.setAttribute("stroke-linecap", "square");
  svg.setAttribute("stroke-linejoin", "miter");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("ct-icon");

  const paths = ICON_PATHS[name] || ICON_PATHS.check;
  for (const d of paths) {
    const pathEl = document.createElementNS(SVG_NS, "path");
    pathEl.setAttribute("d", d);
    svg.appendChild(pathEl);
  }
  return svg;
}
