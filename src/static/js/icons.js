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
