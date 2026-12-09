import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { noteTitle } from '../src/note-title.js';

test('uses a meaningful heading without Markdown, math, or source markers', () => {
  const content = '## 문제 정리\n\n### **주기 수열의 합** $a_n$ [1]\n본문';
  assert.equal(noteTitle(content, '22번 문제 풀어줘'), '주기 수열의 합');
});

test('derives a topic from a question when the answer has generic headings', () => {
  const content = '좋아요. 풀어볼게요.\n\n**풀이 과정**\n**1. 주기 확인**\n본문';
  assert.equal(noteTitle(content, '미적 30번 풀이를 자세히 설명해줘'), '미적 30번 풀이');
  assert.equal(noteTitle(content, '미적 30번 풀어줘'), '미적 30번');
  assert.equal(noteTitle(content, '생성 지연은 뭐야?'), '생성 지연');
});

test('uses useful body text when a follow-up carries no standalone topic', () => {
  const content = '## 풀이\n\n$$\na_{n+3}=a_n\n$$\n\n반복 주기를 세 항씩 묶는다.';
  assert.equal(noteTitle(content, '풀이과정을 더 자세히 설명해줘'), '반복 주기를 세 항씩 묶는다');
  assert.equal(noteTitle('```js\nconst math = true;\n```\n\n**수열의 주기**'), '수열의 주기');
});

test('keeps fallback titles compact and handles notes with only math', () => {
  assert.equal(noteTitle('매우길고띄어쓰기가없는제목에도안전한길이제한이있어요'), '매우길고띄어쓰기가없는제목에도안전한길…');
  assert.equal(noteTitle('\\[\n\\frac{1}{2}\n\\]'), '제목 없는 노트');
  assert.equal(noteTitle('수열의 극한 $a_n'), '수열의 극한');
});
