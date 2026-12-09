import { citedSources } from './pdf-evidence.js';

function validBounds([x, y, width, height]) {
  return [x, y, width, height].every(Number.isFinite)
    && x >= 0 && y >= 0 && width > 0 && height > 0
    && x + width <= 1.000001 && y + height <= 1.000001;
}

export function noteSourceRegion(source, padding = 0) {
  const r = source.region;
  const rects = (source.rects || []).filter(rect => Array.isArray(rect) && rect.length === 4
    && validBounds([rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]]));
  let bounds;
  if (r && validBounds([r.x, r.y, r.width, r.height])) bounds = [r.x, r.y, r.x + r.width, r.y + r.height];
  else if (rects.length) {
    bounds = [Math.min(...rects.map(rect => rect[0])), Math.min(...rects.map(rect => rect[1])),
      Math.max(...rects.map(rect => rect[2])), Math.max(...rects.map(rect => rect[3]))];
  }
  if (!bounds) return undefined;
  const [left, top, right, bottom] = bounds;
  const x = Math.max(0, left - padding), y = Math.max(0, top - padding);
  return { x, y, width: Math.min(1, right + padding) - x, height: Math.min(1, bottom + padding) - y };
}

export function noteSourceLocation(source) {
  return { id: source.documentId, page: source.page, text: source.text, region: noteSourceRegion(source) };
}

export function noteSourceSlots(sources = []) {
  const slots = [];
  for (const source of sources) {
    if (Number.isInteger(source.number) && source.number > 0 && source.number <= 99) slots[source.number - 1] = source;
  }
  return slots;
}

export function captureNoteSources(content, sources = []) {
  return citedSources({ content, sources }).map(({ number, source }) => ({ ...source, number }));
}

export function noteSourceUrl(source, preview = false) {
  const base = `/api/documents/${encodeURIComponent(source.documentId)}`;
  if (!preview) return `${base}/file`;
  const area = noteSourceRegion(source, 0.018);
  return `${base}/preview/${source.page}${area ? `?bounds=${Object.values(area).join(',')}` : ''}`;
}
