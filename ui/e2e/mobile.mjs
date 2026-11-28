// Phone-width check (WBS 3.6): the study flow at 390px wide, on touch.
// Each step must leave the page without sideways scrolling (no element past the screen edge
// unless a scrolling box clips it), and the controls it needs must be reachable.
// usage: BASE=http://127.0.0.1:8000 PDF=<file> OUT=<result.json> [WIDTH=390] node e2e/mobile.mjs
// Assumes the e-commerce issue paper; with the stand-in generation server the answers are not checked.
import { chromium } from 'playwright';
import { writeFile, mkdir } from 'node:fs/promises';

const BASE = process.env.BASE ?? 'http://127.0.0.1:8000';
const { PDF, OUT = 'mobile.json', SHOTS = 'shots-mobile' } = process.env;
const WIDTH = Number(process.env.WIDTH ?? 390);
if (!PDF) throw new Error('set PDF');
await mkdir(SHOTS, { recursive: true });

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: WIDTH, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
const page = await context.newPage();
const errors = [];
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => message.type() === 'error' && errors.push(message.text()));

const results = [];
let shotNumber = 0;
async function run(id, name, body) {
  const started = Date.now();
  let status = 'pass', detail = '';
  try {
    detail = (await body()) || '';
    await page.waitForTimeout(300);
    const wide = await overflow();
    if (wide.length) throw new Error(`wider than the screen: ${wide.join(' | ')}`);
  } catch (error) { status = 'fail'; detail = error.message.split('\n')[0]; }
  shotNumber += 1;
  await page.screenshot({ path: `${SHOTS}/${String(shotNumber).padStart(2, '0')}-${id}.png` }).catch(() => {});
  const seconds = +((Date.now() - started) / 1000).toFixed(1);
  results.push({ id, name, status, seconds, detail });
  console.log(`${status === 'pass' ? '✓' : '✗'} ${id} ${name} [${seconds}s] ${detail}`);
}
// elements past the left or right edge that no scrolling or clipping box keeps inside the screen
const overflow = () => page.evaluate(() => {
  const width = window.innerWidth, out = new Set();
  if (document.documentElement.scrollWidth > width + 1) out.add(`page ${document.documentElement.scrollWidth}px`);
  for (const element of document.querySelectorAll('body *')) {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height || getComputedStyle(element).visibility === 'hidden') continue;
    if (box.right <= width + 1 && box.left >= -1) continue;
    let parent = element.parentElement, clipped = false;
    while (parent && parent !== document.body && !clipped) {
      const bounds = parent.getBoundingClientRect();
      clipped = /(auto|scroll|hidden|clip)/.test(getComputedStyle(parent).overflowX) && bounds.right <= width + 1 && bounds.left >= -1;
      parent = parent.parentElement;
    }
    if (!clipped) out.add(`${element.tagName.toLowerCase()}.${[...element.classList].join('.')} ${Math.round(box.left)}–${Math.round(box.right)}`);
  }
  return [...out].slice(0, 6);
});
const sidebar = page.locator('aside.sidebar');
async function nav(label) {
  if (!(await sidebar.isVisible())) await page.getByRole('button', { name: '사이드바 전환' }).tap();
  await sidebar.locator('nav .nav-item', { hasText: label }).first().tap();
  if (await sidebar.isVisible()) throw new Error('the sidebar stays over the page after a pick');
}
const MAIN = '.chat-pane:not(.side-pane)', SIDE = '.chat-pane.side-pane';
async function ask(question, pane = MAIN) {
  const answers = page.locator(`${pane} .message.assistant`);
  const before = await answers.count();
  const box = page.locator(`${pane} .composer textarea`);
  await box.fill(question);
  await page.locator(`${pane} .send-button`).tap();
  await page.waitForTimeout(300);
  await page.locator(`${pane} .send-button`).waitFor({ timeout: 180000 });
  if (await answers.count() !== before + 1) throw new Error('no answer');
  return answers.nth(before);
}
const overlaps = (a, b) => a && b && a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

await run('home', 'first screen, sidebar closed', async () => {
  await page.goto(BASE);
  if (await sidebar.isVisible()) throw new Error('the sidebar is open over the first screen');
});
await run('sidebar', 'sidebar opens over the page and a tap beside it closes it', async () => {
  await page.getByRole('button', { name: '사이드바 전환' }).tap();
  await sidebar.waitFor();
  await page.mouse.click(WIDTH - 20, 400);   // the backdrop, right of the 235px sidebar
  if (await sidebar.isVisible()) throw new Error('still open after a tap beside it');
});
await run('workspace', 'new workspace from the sidebar', async () => {
  await page.getByRole('button', { name: '사이드바 전환' }).tap();
  await page.getByRole('button', { name: '새 작업 공간' }).tap();
  await page.locator('.modal input').first().fill(`모바일 ${WIDTH}`);
  await page.getByRole('button', { name: '작업 공간 만들기' }).tap();
  await page.waitForTimeout(300);
  if (await sidebar.isVisible()) await page.mouse.click(WIDTH - 20, 400);
});
await run('upload', 'upload a PDF on the documents page', async () => {
  await nav('문서');
  await page.locator('input[type=file]').setInputFiles(PDF);
  const status = page.locator('.document-index-status').first();
  await status.waitFor({ timeout: 60000 });
  for (let i = 0; i < 600 && !(await status.innerText()).includes('검색 가능'); i += 1) await page.waitForTimeout(250);
  if (!(await status.innerText()).includes('검색 가능')) throw new Error(`not indexed: ${await status.innerText()}`);
});
await run('reader', 'the reader fills the screen', async () => {
  await page.locator('.document-name').first().tap();
  await page.locator('.document-reader .textLayer span').first().waitFor({ timeout: 60000 });
  const box = await page.locator('.document-reader').boundingBox();
  if (box.width < WIDTH - 20) throw new Error(`reader ${Math.round(box.width)}px wide`);
});
let answer;
await run('ask', 'ask about the document; the 문서 보기 button leaves the question clear', async () => {
  await page.getByRole('button', { name: '문서에 질문' }).tap();
  answer = await ask('이커머스가 소비자 후생에 준 영향은?');
  const button = await page.locator('.reader-return-button').boundingBox();
  const question = await page.locator(`${MAIN} .message.user`).first().boundingBox();
  if (overlaps(button, question)) throw new Error('the 문서 보기 button covers the question');
  return `sources ${await answer.locator('.answer-source-link').count()}`;
});
await run('citation', 'a source opens the reader at its highlight', async () => {
  await answer.locator('.answer-source-link').first().tap();
  await page.locator('.document-reader .pdf-highlight').first().waitFor({ timeout: 15000 });
  return `highlights ${await page.locator('.document-reader .pdf-highlight').count()}`;
});
await run('notes', 'the notes list opens in the reader', async () => {
  await page.getByRole('button', { name: /^필기 \d+$/ }).tap();
  await page.locator('.reader-notes li').first().waitFor({ timeout: 10000 });
});
await run('back', '대화 보기 returns to the chat', async () => {
  await page.locator('.reader-back-to-chat').tap();
  await page.locator(`${MAIN} .composer textarea`).waitFor();
});
await run('side', 'side chat opens over the chat, answers, and closes', async () => {
  await answer.getByRole('button', { name: '대화 이어가기' }).tap();
  await ask('더 쉽게 설명해 주세요', SIDE);
  await page.locator(SIDE).getByRole('button', { name: /닫기/ }).first().tap();
  if (await page.locator(SIDE).count()) throw new Error('the side chat is still open');
});
for (const [id, label] of [['notes-page', '노트'], ['tasks', '할 일'], ['journal', '일지'], ['canvas', '캔버스'], ['concepts', '개념 정리']]) {
  await run(id, `${label} page`, () => nav(label));
}
await run('memory', 'memory page from the top bar', async () => {
  await page.getByRole('button', { name: '기억' }).tap();
  await page.getByRole('heading', { name: /기억하고 싶은/ }).waitFor({ timeout: 5000 });
});
await run('quick', 'quick note from the top bar', async () => {
  await page.getByRole('button', { name: /빠른 기록/ }).tap();
  await page.locator('.modal').waitFor({ timeout: 5000 });
  await page.keyboard.press('Escape');
});

const summary = { base: BASE, width: WIDTH, pdf: PDF.split('/').pop(), at: new Date().toISOString(), results, consoleErrors: errors };
await writeFile(OUT, JSON.stringify(summary, null, 1));
const count = status => results.filter(result => result.status === status).length;
console.log(`${count('pass')} pass, ${count('fail')} fail; console errors: ${errors.length}`);
await browser.close();
