import test from 'node:test';
import assert from 'node:assert/strict';
import { captureNoteSources, noteSourceLocation, noteSourceSlots, noteSourceUrl } from '../src/note-sources.js';

test('saving citations keeps only cited PDFs at their original citation numbers', () => {
  const first = { documentId: 'first', page: 1 };
  const second = { documentId: 'second', page: 4, name: '교재.pdf' };
  const third = { documentId: 'third', page: 2 };
  const saved = captureNoteSources('정의는 [2]에서 읽을 수 있습니다.', [first, second, third]);
  assert.deepEqual(saved, [{ ...second, number: 2 }]);
  assert.equal(noteSourceSlots(saved)[1], saved[0]);
  assert.equal(noteSourceSlots(saved)[0], undefined);
  assert.deepEqual(captureNoteSources('아무 출처도 없습니다.', [first, second]), []);
});

test('note source opens the original page and previews the cited region', () => {
  const source = { documentId: 'a/b', page: 12, rects: [[0.2, 0.2, 0.5, 0.5]], text: '원문' };
  assert.deepEqual(noteSourceLocation(source), {
    id: 'a/b', page: 12, text: '원문', region: { x: 0.2, y: 0.2, width: 0.3, height: 0.3 },
  });
  assert.equal(noteSourceUrl(source), '/api/documents/a%2Fb/file');
  assert.match(noteSourceUrl(source, true), /^\/api\/documents\/a%2Fb\/preview\/12\?bounds=/);
  assert.equal(noteSourceUrl({ ...source, rects: [] }, true), '/api/documents/a%2Fb/preview/12');
});
