import assert from 'node:assert/strict';
import test from 'node:test';
import { adopt, changes, confusedNotes, confusedSpots, snapshot } from '../src/records.js';

const state = () => ({
  workspaceId: 'w1', activeChatId: 'c1', branchId: null,
  workspaces: [{ id: 'w1', name: '운영체제' }],
  chats: [{ id: 'c1', workspaceId: 'w1', messages: [] }],
  notes: [], tasks: [{ id: 't1', workspaceId: 'w1', text: '읽기', done: false }], memories: [], cards: [], edges: [],
});

test('only changed and removed records are sent', () => {
  const before = state();
  const saved = snapshot(before);
  assert.deepEqual(changes(saved, before), { upserts: [], deletes: [], next: saved });
  const after = { ...before, tasks: [{ ...before.tasks[0], done: true }], chats: [], concepts: [{ id: 'k1', workspaceId: 'w1', name: '교착' }] };
  const { upserts, deletes, next } = changes(saved, after);
  assert.deepEqual(upserts.map(item => `${item.kind}/${item.body.id}`), ['tasks/t1', 'concepts/k1']);
  assert.deepEqual(deletes, [{ kind: 'chats', id: 'c1' }]);
  assert.deepEqual(changes(next, after).upserts, []);
});

test('a first run sends everything this browser holds', () => {
  assert.equal(changes(new Map(), state()).upserts.length, 3);
});

test('server records replace local ones and keep a valid place', () => {
  const records = { workspaces: [{ id: 'w2', name: '서버 공간' }], chats: [{ id: 'c9', workspaceId: 'w2', messages: [] }], notes: [], tasks: [], memories: [], cards: [], edges: [], concepts: [] };
  const adopted = adopt(state(), records);
  assert.equal(adopted.workspaceId, 'w2');
  assert.equal(adopted.activeChatId, 'c9');
  assert.deepEqual(adopted.tasks, []);
  assert.equal(adopt({ ...state(), workspaceId: 'w2', activeChatId: 'c9' }, records).activeChatId, 'c9');
});

test('notes still marked confusing become context, understood ones do not', () => {
  const chats = [{ messages: [
    { role: 'user', content: 'TTFT가 왜\n길어지나요' },
    { role: 'assistant', sources: [{ page: 2 }, { page: 5 }], pdfNotes: { 1: { memo: 'a' }, 2: { memo: 'b', status: 'understood' } } },
  ] }];
  assert.equal(confusedNotes(chats), '아직 헷갈려하는 곳: 2쪽 TTFT가 왜 길어지나요');
  assert.equal(confusedNotes([{ messages: [] }]), '');
});

test('folder assignment persists with its workspace and note records', () => {
  const before = state();
  const folder = { id: 'folder-a', title: '논문' };
  const note = { id: 'n1', workspaceId: 'w1', folderId: folder.id, title: '실험 한계',
    nodes: [{ id: 'b1', depth: 0, text: '한 기관의 데이터만 사용했다.' }] };
  const after = { ...before, workspaces: [{ ...before.workspaces[0], noteFolders: [folder] }], notes: [note] };
  const { upserts } = changes(snapshot(before), after);
  assert.deepEqual(upserts.map(({ kind }) => kind), ['workspaces', 'notes']);
  const restored = adopt(before, after);
  assert.deepEqual(restored.workspaces[0].noteFolders, [folder]);
  assert.equal(restored.notes[0].folderId, folder.id);
});

test('each confusing note keeps the place to reopen it', () => {
  const chats = [{ id: 'c1', messages: [
    { role: 'user', content: '체리슈머는 뭐예요?' },
    { id: 'a1', role: 'assistant', sources: [{ page: 3, documentId: 'd1', name: '이슈페이퍼' }, { page: 5 }], pdfNotes: { 1: { memo: '' }, 2: { memo: '', status: 'understood' } } },
  ] }];
  assert.deepEqual(confusedSpots(chats), [{ chatId: 'c1', answerId: 'a1', number: 1, page: 3, documentId: 'd1', name: '이슈페이퍼', question: '체리슈머는 뭐예요?' }]);
});
