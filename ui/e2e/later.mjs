// Later-feature counts on these screens, as PRD 4절 states them:
//   S4  3 scenarios: ask about a chosen sentence -> a note stays at that spot, clicking it opens it again
//   S6  3 scenarios: ask in the side chat and close it -> the main chat goes on where it was,
//       and the side Q&A sits under the note at that spot (also after a reload). A side answer the
//       model withholds (S3) is still that Q&A and counts for S6; S6answered counts the answered ones
//   S8  a document with 3+ note places -> every place is a PDF annotation in the download
//   S7  (with S7_DIR) each HWP · HWPX · DOCX · PPTX file becomes a PDF and answers a question
// Each scenario is recorded pass / fail with what was seen; a failed one does not stop the run.
// usage: BASE=http://127.0.0.1:8000 PDF=<file> OUT=<result.json> PY=<python with PyMuPDF> [S7_DIR=<dir>] node e2e/later.mjs
// Assumes an empty store and the e-commerce issue paper used for the rehearsal. With the stand-in
// generation server (one that always answers alike) the run checks the screens only; its counts are not measurements.
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import { writeFile, readFile, mkdir } from 'node:fs/promises';

const BASE = process.env.BASE ?? 'http://127.0.0.1:8000';
const { PDF, OUT = 'later.json', SHOTS = 'shots-later', PY = 'python3', S7_DIR } = process.env;
const WORKSPACE = 'Later 기능 확인';
if (!PDF) throw new Error('set PDF');
const SPOTS = [
  { page: 2, pick: '양적 성장과 질적 변화', ask: '이게 무슨 뜻이에요?', side: '양적 성장과 질적 변화는 어떻게 달라요?', next: '방금 설명을 한 줄로 정리해 주세요.' },
  { page: 5, pick: '경제적 이익뿐만', ask: '이 문장을 쉽게 풀어 주세요.', side: '사회적 · 심리적 이익의 예를 들어 주세요.', next: '그 내용을 시험 답안처럼 정리해 주세요.' },
  { page: 6, pick: '스마트한 소비자', ask: '여기서 말하는 소비자는 어떤 사람들이에요?', side: '그런 소비자가 늘면 기업은 어떻게 해요?', next: '핵심만 두 줄로 다시 알려 주세요.' },
];
// annotations of a PDF as JSON lines: page, type, author, content, rect
const ANNOTS = `import fitz, json, sys
d = fitz.open(sys.argv[1])
print(json.dumps([{"page": p.number + 1, "type": a.type[1], "title": a.info.get("title", ""), "content": a.info.get("content", ""), "rect": [round(v) for v in a.rect]} for p in d for a in (p.annots() or [])], ensure_ascii=False))`;
await mkdir(SHOTS, { recursive: true });

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
const page = await context.newPage();
const errors = [];
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => message.type() === 'error' && errors.push(message.text()));

const results = [];
async function run(id, name, body) {
  const started = Date.now();
  let status = 'pass', detail = '';
  try { detail = (await body()) || ''; if (detail.startsWith('partial')) status = 'partial'; }
  catch (error) { status = 'fail'; detail = error.message.split('\n')[0]; await page.screenshot({ path: `${SHOTS}/fail-${id}.png` }).catch(() => {}); }
  const seconds = +((Date.now() - started) / 1000).toFixed(1);
  results.push({ id, name, status, seconds, detail });
  console.log(`${status === 'pass' ? '✓' : status === 'fail' ? '✗' : '–'} ${id} ${name} [${seconds}s] ${detail}`);
  return status === 'pass';
}
const shot = name => page.screenshot({ path: `${SHOTS}/${name}.png` });
const nav = label => page.locator('.sidebar nav .nav-item', { hasText: label }).first().click();
const MAIN = '.chat-pane:not(.side-pane)', SIDE = '.chat-pane.side-pane';
const norm = text => (text || '').normalize('NFC').replace(/\s+/g, '');
async function ask(question, pane = MAIN) {
  const answers = page.locator(`${pane} .message.assistant`);
  const before = await answers.count();
  const box = page.locator(`${pane} .composer textarea`);
  await box.fill(question);
  await box.press('Enter');
  await page.waitForTimeout(300);
  await page.locator(`${pane} .send-button`).waitFor({ timeout: 180000 });
  if (await answers.count() !== before + 1) throw new Error(`no answer: ${await page.locator('.inline-error').innerText().catch(() => '')}`);
  return answers.nth(before);
}
const records = async () => (await page.request.get(`${BASE}/api/records`)).json();
async function lastAnswerRecord(question) {
  await page.waitForTimeout(1500);
  for (const chat of (await records()).chats.toReversed()) {
    const index = chat.messages.findLastIndex(message => message.role === 'user' && message.content === question);
    if (index >= 0) return { chat, message: chat.messages[index + 1] };
  }
  throw new Error('the answer is not in the saved records');
}
async function gotoPdfPage(number) {
  const input = page.getByLabel('이동할 페이지');
  await input.fill(String(number));
  await input.press('Enter');
  await page.locator(`.pdf-sheet[aria-label="${number}쪽 본문"] .textLayer span`).first().waitFor({ timeout: 30000 });
}
async function openDocument() {
  await nav('문서');
  await page.locator('.document-name').first().click();
  await page.locator('.document-reader .textLayer span').first().waitFor({ timeout: 60000 });
}
// the card of one note in the reader's notes list, opened
async function noteCard(spot) {
  if (!(await page.locator('.reader-notes').count())) await page.getByRole('button', { name: /^필기 \d+$/ }).click();
  const row = page.locator('.reader-notes > ul > li > button').filter({ hasText: `${spot.notePage}쪽` }).filter({ hasText: spot.ask });
  await row.first().waitFor({ timeout: 10000 });
  if ((await row.first().getAttribute('aria-expanded')) !== 'true') await row.first().click();
  const card = page.locator(`.reader-note[data-note-id="${spot.answerId}-${spot.number}"]`);
  await card.waitFor({ timeout: 10000 });
  return card;
}

await run('setup', 'uploaded + indexed + opened', async () => {
  await page.goto(BASE);
  await page.getByRole('button', { name: '새 작업 공간' }).click();
  await page.locator('.modal input').first().fill(WORKSPACE);
  await page.getByRole('button', { name: '작업 공간 만들기' }).click();
  await nav('문서');
  await page.locator('input[type=file]').setInputFiles(PDF);
  const status = page.locator('.document-index-status').first();
  await status.waitFor({ timeout: 60000 });
  for (let i = 0; i < 600 && !(await status.innerText()).includes('검색 가능'); i += 1) await page.waitForTimeout(250);
  if (!(await status.innerText()).includes('검색 가능')) throw new Error(`not indexed: ${await status.innerText()}`);
  await openDocument();
  return PDF.split('/').pop();
});

// ---- S4: a note at the chosen sentence (or the first cited passage), opened again by a click
const spots = [];
for (const [i, spot] of SPOTS.entries()) {
  await run(`S4-${i + 1}`, `note at the chosen sentence, page ${spot.page}`, async () => {
    await gotoPdfPage(spot.page);
    const span = page.locator(`.pdf-sheet[aria-label="${spot.page}쪽 본문"] .textLayer span`, { hasText: spot.pick }).first();
    await span.waitFor({ timeout: 20000 });
    const chosen = await span.evaluate(node => {
      const range = document.createRange();
      range.selectNodeContents(node);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      return node.textContent;
    });
    await page.getByRole('button', { name: '이 부분 질문하기' }).click();
    const answer = await ask(spot.ask);
    if (await answer.locator('.answer-flag.abstained').count()) throw new Error('the question was withheld');
    const { chat, message } = await lastAnswerRecord(spot.ask);
    const [number] = Object.keys(message.pdfNotes || {});
    if (!number) throw new Error('the answer left no note');
    const source = message.sources[number - 1];
    const firstCited = Number(message.content.match(/\[(\d+)\]/)?.[1]);
    const holds = norm(source.text).includes(norm(chosen).slice(0, 12));
    if (!holds && +number !== firstCited) throw new Error(`the note sits on [${number}], neither at the chosen sentence nor at the first citation [${firstCited}]`);
    await gotoPdfPage(source.page);
    const pin = page.locator(`.pdf-sheet[aria-label="${source.page}쪽 본문"] .pdf-note-marker[aria-label*=${JSON.stringify(spot.ask)}]`).first();
    await pin.waitFor({ timeout: 30000 });
    if ((await page.locator('.reader-note').count())) await page.getByRole('button', { name: /^필기 \d+$/ }).click();   // start closed
    await pin.click();
    const memos = await page.locator('.reader-note textarea').evaluateAll(nodes => nodes.map(node => node.value));
    const memo = message.pdfNotes[number].memo;
    if (!memo.trim() || !memos.includes(memo)) throw new Error(`clicking the pin did not open the note (cards: ${memos.length})`);
    spots[i] = { ...spot, chatId: chat.id, answerId: message.id, number: +number, notePage: source.page };
    await shot(`s4-${i + 1}`);
    return `note [${number}] on page ${source.page}, ${holds ? 'holding the chosen sentence' : 'at the first cited passage'}; card: “${memo.slice(0, 40)}”`;
  });
}

// ---- S6: side chat from the answer; closing it leaves the main chat where it was; the Q&A sits under the note
for (const [i] of SPOTS.entries()) {
  await run(`S6-${i + 1}`, 'side chat, main chat goes on, Q&A under the note', async () => {
    const spot = spots[i];
    if (!spot) throw new Error('S4 left no note for this scenario');
    const card = await noteCard(spot);
    await card.getByRole('button', { name: '대화에서 보기' }).click();
    const owner = page.locator(`${MAIN} [data-message-id="${spot.answerId}"]`);
    await owner.waitFor({ timeout: 10000 });
    const box = page.locator(`${MAIN} .composer textarea`);
    await box.fill(spot.next);
    const list = page.locator(`${MAIN} .messages`);
    await list.evaluate(node => { node.style.scrollBehavior = 'auto'; node.scrollTop = Math.floor((node.scrollHeight - node.clientHeight) / 2); });
    const where = async () => ({ top: await list.evaluate(node => node.scrollTop), y: (await owner.boundingBox())?.y });
    const before = await where();
    const scrolls = await list.evaluate(node => node.scrollHeight > node.clientHeight);
    await owner.getByRole('button', { name: '대화 이어가기' }).click();
    await page.locator(SIDE).waitFor({ timeout: 10000 });
    const sideAnswer = await ask(spot.side, SIDE);
    // S6 is about where the side Q&A goes; a side answer the model withholds (S3) is still that Q&A, counted apart
    spot.sideWithheld = (await sideAnswer.locator('.answer-flag.abstained').count()) > 0;
    await page.locator(SIDE).getByRole('button', { name: '이어진 대화 닫기' }).click();
    await page.locator(SIDE).waitFor({ state: 'detached', timeout: 5000 });
    const after = await where();
    if (Math.abs(after.top - before.top) > 2 || Math.abs((after.y ?? 0) - (before.y ?? 0)) > 4) throw new Error(`the main chat moved: scroll ${before.top} -> ${after.top}, answer y ${before.y} -> ${after.y}`);
    if ((await box.inputValue()) !== spot.next) throw new Error('the draft in the main chat was lost');
    await ask(spot.next);
    const saved = await records();
    const parent = saved.chats.find(chat => chat.id === spot.chatId);
    const child = saved.chats.find(chat => chat.parentId === spot.chatId && chat.sourceMessageId === spot.answerId);
    if (!parent.messages.some(message => message.role === 'user' && message.content === spot.next)) throw new Error('the next question did not go to the main chat');
    if (!child || child.messages.length !== 2 || child.messages[0].content !== spot.side) throw new Error(`the side chat holds ${child?.messages.length ?? 0} messages`);
    spot.sideChatId = child.id;
    const noteSide = (await noteCard(spot)).locator('.note-side');
    await noteSide.waitFor({ timeout: 5000 });
    const text = await noteSide.innerText();
    if (!text.includes(spot.side)) throw new Error(`the note shows “${text.slice(0, 60)}”, not the side question`);
    const listed = await page.locator('.reader-notes > ul > li > button').filter({ hasText: spot.side }).count();
    if (listed) throw new Error('the side answer is also listed as a note of its own');
    await shot(`s6-${i + 1}`);
    return `${spot.sideWithheld ? 'side answer withheld by the model; ' : ''}answer stayed at y ${Math.round(before.y)}, scroll ${before.top} -> ${after.top}${scrolls ? '' : ' (the chat fits, nothing to scroll)'}; draft kept and sent to the main chat; side Q&A under the note on page ${spot.notePage}`;
  });
}

const kept = new Set();
await run('S6-reload', 'side Q&A still under the notes after a reload', async () => {
  await page.reload();
  await page.locator('.sidebar').waitFor();
  await openDocument();
  for (const [i, spot] of spots.entries()) {
    if (!spot?.sideChatId) continue;
    const text = await (await noteCard(spot)).locator('.note-side').innerText().catch(() => '');
    if (text.includes(spot.side)) kept.add(i);
  }
  const tried = spots.filter(spot => spot?.sideChatId).length;
  if (kept.size !== tried) throw new Error(`${kept.size} of ${tried} side threads are under their notes after the reload`);
  return `${kept.size} of ${tried}`;
});

// ---- S8: every note place is an annotation in the downloaded PDF
let placesInPdf = 0, places = 0, sideInPdf = 0;
await run('S8', 'notes PDF holds every note place', async () => {
  if (!(await page.locator('.reader-notes').count())) await page.getByRole('button', { name: /^필기 \d+$/ }).click();
  const rows = await page.locator('.reader-notes > ul > li > button').evaluateAll(nodes => nodes.map(node => {
    const [where, question] = [...node.querySelectorAll('span')].map(span => span.textContent);
    return { page: Number(where.replace('쪽', '')), question };
  }));
  places = rows.length;
  if (places < 3) throw new Error(`only ${places} note places on this document`);
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: '필기 PDF 받기' }).click()]);
  const file = `${SHOTS}/notes.pdf`;
  await download.saveAs(file);
  const annots = JSON.parse(execFileSync(PY, ['-c', ANNOTS, file]).toString());
  const notes = annots.filter(annot => annot.type === 'Text' && annot.title === 'LearnBoost 필기');
  placesInPdf = rows.filter(row => notes.some(note => note.page === row.page && note.content.includes(row.question))).length;
  sideInPdf = spots.filter(spot => spot?.sideChatId && notes.some(note => note.page === spot.notePage && note.content.includes(spot.side))).length;
  if (placesInPdf !== places) throw new Error(`${placesInPdf} of ${places} note places are in the PDF`);
  return `${placesInPdf} of ${places} places as sticky notes (${notes.length} notes, ${annots.length - notes.length} other annotations); side Q&A in the PDF: ${sideInPdf}`;
});

// ---- S5 on the screen: a question about a figure outlines the figure region on the cited page.
// The S5 count itself (10 table / figure questions) is bench/s5_regions.py.
await run('S5-screen', 'a figure region is outlined at the cited spot', async () => {
  await nav('문서');
  await page.locator('.document-name').first().click();
  await page.locator('.document-reader .textLayer span').first().waitFor({ timeout: 60000 });
  await page.getByRole('button', { name: '문서에 질문' }).click();
  const question = '그림 1의 소비자동향지수는 어떻게 변했나요?';
  const answer = await ask(question);
  if (await answer.locator('.answer-flag.abstained').count()) throw new Error('withheld');
  const { message } = await lastAnswerRecord(question);
  const numbers = [...new Set([...message.content.matchAll(/\[(\d+)\]/g)].map(match => +match[1]))];
  const number = numbers.find(n => message.sources[n - 1]?.figures?.length);
  if (!number) return `partial: the cited passages (${numbers.map(n => `p.${message.sources[n - 1]?.page}`).join(', ')}) carry no table or figure`;
  const source = message.sources[number - 1];
  await answer.locator('.answer-source-link').filter({ hasText: `[${number}]` }).first().click();
  const box = page.locator(`.pdf-sheet[aria-label="${source.page}쪽 본문"] .pdf-highlight.figure[data-figure="citation-${number}"]`);
  await box.first().waitFor({ state: 'visible', timeout: 30000 });
  await page.waitForTimeout(600);
  await shot('s5-screen');
  return `[${number}] on page ${source.page}: ${await box.count()} region(s) outlined (${source.figures.map(figure => figure.kind).join(', ')})`;
});

// ---- S7: HWP · HWPX · DOCX · PPTX become a PDF and can be asked about. S7_DIR holds the files and
// questions.json: [{ file, question, expect }]; `expect` is checked only with a real generation server.
const s7 = { tried: {}, passed: {} };
if (S7_DIR) {
  const items = JSON.parse(await readFile(`${S7_DIR}/questions.json`, 'utf8'));
  const workspaceId = (await records()).workspaces.find(item => item.name === WORKSPACE)?.id;
  for (const [i, item] of items.entries()) {
    const format = item.file.split('.').pop().toUpperCase();
    s7.tried[format] = (s7.tried[format] || 0) + 1;
    const ok = await run(`S7-${i + 1}`, `${item.file} -> PDF, then a question`, async () => {
      await nav('문서');
      await page.locator('input[type=file]').setInputFiles(`${S7_DIR}/${item.file}`);
      const row = page.locator('.document-row').filter({ hasText: item.file });
      for (let t = 0; t < 960 && !(await row.count()); t += 1) {
        const shown = page.locator('.toast [role=status]');
        const toast = (await shown.count()) ? await shown.innerText() : '';
        if (/올려 주세요|바꾸지 못했어요|열 수 없어요|읽을 수 없는/.test(toast)) throw new Error(`upload refused: ${toast}`);
        await page.waitForTimeout(250);
      }
      const status = row.locator('.document-index-status');
      for (let t = 0; t < 960 && !/검색 가능|실패/.test(await status.innerText()); t += 1) await page.waitForTimeout(250);
      if (!(await status.innerText()).includes('검색 가능')) throw new Error(`not indexed: ${await status.innerText()}`);
      const label = await row.locator('.document-name small').innerText();
      if (!label.includes(`${format}에서 바꾼 PDF`)) throw new Error(`the row reads “${label}”`);
      await row.locator('.document-name').click();
      await page.locator('.document-reader .textLayer span').first().waitFor({ timeout: 60000 });
      await page.getByRole('button', { name: '문서에 질문' }).click();
      const answer = await ask(item.question);
      if (await answer.locator('.answer-flag.abstained').count()) throw new Error('the question was withheld');
      const { message } = await lastAnswerRecord(item.question);
      const documentId = (await (await page.request.get(`${BASE}/api/documents?workspace=${encodeURIComponent(workspaceId)}`)).json()).find(document => document.name === item.file)?.id;
      const pages = [...message.content.matchAll(/\[(\d+)\]/g)].map(match => message.sources[match[1] - 1]).filter(source => source?.documentId === documentId).map(source => source.page);
      if (!pages.length) throw new Error('the answer cites nothing from this document');
      const fake = message.content.includes('(가짜');
      return `${label}; cited page ${[...new Set(pages)].join(',')}; ${fake ? 'fake generation: answer text not checked' : message.content.includes(item.expect) ? `states ${item.expect}` : `partial: does not state ${item.expect}`}`;
    });
    if (ok) s7.passed[format] = (s7.passed[format] || 0) + 1;
  }
}

const passed = prefix => results.filter(result => result.id.startsWith(prefix) && /\d$/.test(result.id) && result.status === 'pass').length;
const counts = {
  S4: `${passed('S4-')}/3`,
  S6: `${SPOTS.filter((_, i) => results.find(result => result.id === `S6-${i + 1}`)?.status === 'pass' && kept.has(i)).length}/3`,
  S8: `${placesInPdf}/${places}`,
  S6answered: `${spots.filter(spot => spot?.sideChatId && !spot.sideWithheld).length}/3`,
  S6inS8: `${sideInPdf}/3`,
  ...(S7_DIR ? { S7: `${Object.values(s7.passed).reduce((a, b) => a + b, 0)}/${Object.values(s7.tried).reduce((a, b) => a + b, 0)}`,
    S7byFormat: Object.fromEntries(Object.entries(s7.tried).map(([format, n]) => [format, `${s7.passed[format] || 0}/${n}`])) } : {}),
};
const real = errors.filter(error => !/favicon/.test(error));
await writeFile(OUT, JSON.stringify({ base: BASE, pdf: PDF.split('/').pop(), at: new Date().toISOString(), counts, results, consoleErrors: real }, null, 2));
const failed = results.filter(result => result.status === 'fail').length;
console.log(`counts ${JSON.stringify(counts)}; ${failed} fail; console errors: ${real.length}`);
if (real.length) console.log(real.slice(0, 5));
await browser.close();
process.exitCode = failed ? 1 : 0;
