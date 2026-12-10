import assert from 'node:assert/strict';
import test from 'node:test';
import {
  deleteFolder, getChildFolders, getFolderDestinations, getFolderPath, getNotesInFolder,
  moveFolder, moveNote,
} from '../src/note-folders.js';
import { adopt, changes, snapshot } from '../src/records.js';

const ids = items => items.map(item => item.id);

function state() {
  return {
    workspaceId: 'course',
    workspaces: [
      { id: 'course', noteFolders: [
        { id: 'lectures', title: '강의' },
        { id: 'week', title: '1주차', parentId: 'lectures' },
        { id: 'review', title: '복습', parentId: 'week' },
        { id: 'exams', title: '시험' },
      ] },
      { id: 'other', noteFolders: [{ id: 'homework', title: '과제' }] },
    ],
    chats: [],
    notes: [
      { id: 'quick', workspaceId: 'course', title: '메모' },
      { id: 'summary', workspaceId: 'course', folderId: 'week', title: '정리' },
      { id: 'topic', workspaceId: 'course', folderId: 'review', title: '개념' },
      { id: 'proof', workspaceId: 'other', folderId: 'homework', title: '증명' },
    ],
  };
}

test('existing unfiled notes and flat folders remain at the root', () => {
  const { workspaces: [{ noteFolders }], notes } = state();
  const courseNotes = notes.filter(note => note.workspaceId === 'course');
  assert.deepEqual(ids(getChildFolders(noteFolders, null)), ['lectures', 'exams']);
  assert.deepEqual(ids(getChildFolders(noteFolders, 'lectures')), ['week']);
  assert.deepEqual(ids(getFolderPath(noteFolders, 'review')), ['lectures', 'week', 'review']);
  assert.deepEqual(ids(getNotesInFolder(courseNotes, noteFolders, null)), ['quick']);
  assert.deepEqual(ids(getNotesInFolder(courseNotes, noteFolders, 'week')), ['summary']);
  assert.deepEqual(getNotesInFolder(courseNotes, noteFolders, 'lectures'), []);
});

test('folder moves preserve descendants and reject loops, foreign destinations, and no-ops', () => {
  const before = state();
  const [{ noteFolders }] = before.workspaces;
  assert.deepEqual(ids(getFolderDestinations(noteFolders, 'week')), ['lectures', 'exams']);
  assert.equal(moveFolder(before, 'course', 'lectures', 'review'), before);
  assert.equal(moveFolder(before, 'course', 'week', 'week'), before);
  assert.equal(moveFolder(before, 'course', 'week', 'homework'), before);
  assert.equal(moveFolder(before, 'course', 'week', 'lectures'), before);
  assert.equal(moveFolder(before, 'course', 'lectures', null), before);

  const moved = moveFolder(before, 'course', 'week', 'exams');
  assert.deepEqual(ids(getFolderPath(moved.workspaces[0].noteFolders, 'review')), ['exams', 'week', 'review']);
  assert.equal(moved.workspaces[1], before.workspaces[1]);
  assert.equal(moved.notes, before.notes);
  const root = moveFolder(moved, 'course', 'week', null);
  assert.deepEqual(ids(getFolderPath(root.workspaces[0].noteFolders, 'review')), ['week', 'review']);
});

test('notes can move to a nested folder or the root of their own workspace', () => {
  const before = state();
  assert.equal(moveNote(before, 'course', 'quick', 'homework'), before);
  assert.equal(moveNote(before, 'course', 'proof', 'lectures'), before);
  assert.equal(moveNote(before, 'course', 'summary', 'week'), before);
  assert.equal(moveNote(before, 'course', 'quick', null), before);

  const moved = moveNote(before, 'course', 'quick', 'review');
  assert.equal(moved.notes[0].folderId, 'review');
  assert.equal(moved.notes.at(-1), before.notes.at(-1));
  assert.equal(moved.workspaces, before.workspaces);
  assert.equal(moveNote(moved, 'course', 'quick', null).notes[0].folderId, undefined);
});

test('deleting a folder moves its contents up one level and persists both records', () => {
  const before = state();
  const after = deleteFolder(before, 'course', 'week');
  const folder = after.workspaces[0].noteFolders.find(item => item.id === 'review');
  assert.equal(folder.parentId, 'lectures');
  assert.equal(after.notes[1].folderId, 'lectures');
  assert.equal(after.notes[2], before.notes[2]);
  assert.equal(after.notes[3], before.notes[3]);
  assert.equal(after.workspaces[1], before.workspaces[1]);
  assert.deepEqual(changes(snapshot(before), after).upserts.map(({ kind }) => kind), ['workspaces', 'notes']);

  const restored = adopt(before, JSON.parse(JSON.stringify(after)));
  assert.deepEqual(ids(getFolderPath(restored.workspaces[0].noteFolders, 'review')), ['lectures', 'review']);
  assert.equal(restored.notes[1].folderId, 'lectures');
});

test('missing parents and cycles do not strand existing content or allow malformed destinations', () => {
  const before = state();
  const folders = before.workspaces[0].noteFolders;
  folders.push({ id: 'orphan', parentId: 'missing' });
  folders.push({ id: 'loop-a', parentId: 'loop-b' }, { id: 'loop-b', parentId: 'loop-a' });
  assert.deepEqual(ids(getFolderPath(folders, 'orphan')), ['orphan']);
  assert.deepEqual(ids(getFolderPath(folders, 'loop-a')), ['loop-a']);
  assert.deepEqual(ids(getChildFolders(folders, null)), ['lectures', 'exams', 'orphan', 'loop-a', 'loop-b']);
  assert.deepEqual(ids(getNotesInFolder([{ id: 'lost', folderId: 'missing' }], folders, null)), ['lost']);
  assert.ok(!getFolderDestinations(folders).some(folder => folder.id.startsWith('loop-')));
  assert.equal(moveNote(before, 'course', 'quick', 'loop-a'), before);
  assert.equal(moveFolder(before, 'course', 'week', 'loop-b'), before);
});
