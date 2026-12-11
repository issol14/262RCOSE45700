import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft, ChevronRight, Download, Ellipsis, Folder, FolderInput, FolderPlus,
  MessageSquare, NotebookPen, Pencil, Plus, Search, Trash2,
} from 'lucide-react';
import { AssistantMarkdown } from './markdown.js';
import { NoteSources } from './note-sources.jsx';
import { noteSourceLocation, noteSourceSlots } from './note-sources.js';
import { deleteFolder, getChildFolders, getFolderDestinations, getFolderPath, getNotesInFolder, moveFolder, moveNote } from './note-folders.js';
import { downloadJson, uid } from './store';
import './notes-page.css';

const titleOf = item => item.title || '제목 없는 노트';
const searchable = value => value.normalize('NFKC').toLocaleLowerCase();

export function NotesPage({
  state, update, workspace, noteId, setNoteId, addNote, createChat,
  showContextMenu, documents, setReader, notify, Dialog, IconButton,
}) {
  const folders = workspace.noteFolders || [];
  const notes = state.notes.filter(item => item.workspaceId === workspace.id);
  const note = notes.find(item => item.id === noteId);
  const savedFolderId = folders.some(item => item.id === note?.folderId) ? note.folderId : null;
  const [selectedFolderId, setFolderId] = useState(savedFolderId);
  const [query, setQuery] = useState('');
  const [dialog, setDialog] = useState(null);
  const [editing, setEditing] = useState(false);
  const [dropTarget, setDropTarget] = useState(undefined);
  const dragged = useRef(null);
  const path = getFolderPath(folders, selectedFolderId);
  const folderId = path.at(-1)?.id ?? null;
  const search = searchable(query.trim());
  const visibleFolders = search ? folders.filter(item => searchable(item.title).includes(search)) : getChildFolders(folders, folderId);
  const visibleNotes = search
    ? notes.filter(item => [item.title, ...item.nodes.map(node => node.text)].some(value => searchable(value).includes(search)))
    : getNotesInFolder(notes, folders, folderId);
  const body = note?.nodes.map(node => node.text).join('\n\n') || '';
  const availableSources = note?.sources?.filter(source => documents.some(doc => doc.id === source.documentId));
  const nameTaken = dialog && dialog.kind !== 'move' && dialog.type !== 'note' &&
    getChildFolders(folders, dialog.parentId).some(item => item.id !== dialog.item?.id && item.title === dialog.value.trim());

  useEffect(() => {
    setEditing(false);
    if (note?.id) setFolderId(savedFolderId);
  }, [note?.id, savedFolderId]);

  function folderLabel(id) {
    return getFolderPath(folders, id).map(item => item.title).join(' / ') || '노트 최상위';
  }

  function openFolder(id) {
    setFolderId(id);
    setNoteId(null);
    setQuery('');
  }

  function openNote(item) {
    setFolderId(getFolderPath(folders, item.folderId).at(-1)?.id ?? null);
    setNoteId(item.id);
    setQuery('');
  }

  function newNote() {
    const item = addNote();
    if (folderId) update(previous => moveNote(previous, workspace.id, item.id, folderId));
    setQuery('');
  }

  function changeNote(item, patch) {
    update(previous => ({ ...previous,
      notes: previous.notes.map(entry => entry.id === item.id && entry.workspaceId === workspace.id ? { ...entry, ...patch } : entry),
    }));
  }

  function startNewFolder() {
    setDialog({ kind: 'create', parentId: folderId, value: '' });
  }

  function startRename(item, type) {
    setDialog({ kind: 'rename', item, type, parentId: item.parentId ?? null, value: item.title });
  }

  function startMove(item, type) {
    const location = type === 'folder' ? item.parentId : item.folderId;
    const parentId = getFolderPath(folders, location).at(-1)?.id ?? null;
    setDialog({ kind: 'move', item, type, parentId, value: parentId ?? '' });
  }

  function applyMove(item, type, destinationId) {
    const move = type === 'folder' ? moveFolder : moveNote;
    update(previous => move(previous, workspace.id, item.id, destinationId));
  }

  function removeFolder(item) {
    if (!window.confirm(`“${item.title}” 폴더를 삭제할까요? 노트와 하위 폴더는 한 단계 위로 옮겨져요.`)) return;
    update(previous => deleteFolder(previous, workspace.id, item.id));
    if (folderId === item.id) openFolder(path.at(-2)?.id ?? null);
  }

  function removeNote(item) {
    if (!window.confirm(`“${titleOf(item)}” 노트를 삭제할까요? 캔버스 카드와 연결도 함께 삭제돼요.`)) return;
    update(previous => {
      const cards = new Set(previous.cards.filter(card => card.noteId === item.id).map(card => card.id));
      return { ...previous, notes: previous.notes.filter(entry => entry.id !== item.id),
        cards: previous.cards.filter(card => !cards.has(card.id)),
        edges: previous.edges.filter(edge => !cards.has(edge.from) && !cards.has(edge.to)) };
    });
    if (noteId === item.id) setNoteId(null);
  }

  function submitDialog(event) {
    event.preventDefault();
    if (dialog.kind === 'move') {
      const destinationId = dialog.value || null;
      if (destinationId === dialog.parentId) return;
      applyMove(dialog.item, dialog.type, destinationId);
    } else {
      const title = dialog.value.trim();
      if (!title || nameTaken) return;
      if (dialog.kind === 'rename' && dialog.type === 'note') changeNote(dialog.item, { title });
      else if (dialog.kind === 'rename') {
        update(previous => ({ ...previous, workspaces: previous.workspaces.map(entry => entry.id !== workspace.id ? entry : {
          ...entry, noteFolders: (entry.noteFolders || []).map(item => item.id === dialog.item.id ? { ...item, title } : item),
        }) }));
      } else {
        const item = { id: uid(), title, ...(dialog.parentId ? { parentId: dialog.parentId } : {}) };
        update(previous => ({ ...previous, workspaces: previous.workspaces.map(entry => entry.id !== workspace.id ? entry : {
          ...entry, noteFolders: [...(entry.noteFolders || []), item],
        }) }));
        setQuery('');
      }
    }
    setDialog(null);
  }

  function folderMenu(event, item) {
    showContextMenu(event, [
      { label: '폴더 열기', icon: Folder, action: () => openFolder(item.id) },
      { label: '이름 바꾸기', icon: Pencil, action: () => startRename(item, 'folder') },
      { label: '폴더로 옮기기', icon: FolderInput, action: () => startMove(item, 'folder') },
      { label: '폴더 삭제', icon: Trash2, danger: true, action: () => removeFolder(item) },
    ]);
  }

  function noteMenu(event, item) {
    showContextMenu(event, [
      { label: '노트 열기', icon: NotebookPen, action: () => openNote(item) },
      { label: '이름 바꾸기', icon: Pencil, action: () => startRename(item, 'note') },
      { label: '폴더로 옮기기', icon: FolderInput, action: () => startMove(item, 'note') },
      { label: '노트 내보내기', icon: Download, action: () => downloadJson(item, `${titleOf(item)}.json`) },
      { label: '노트 삭제', icon: Trash2, danger: true, action: () => removeNote(item) },
    ]);
  }

  function startDragging(event, item, type) {
    dragged.current = { item, type };
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', titleOf(item));
  }

  function endDragging() {
    dragged.current = null;
    setDropTarget(undefined);
  }

  function dropEvents(destinationId) {
    const canDrop = () => {
      const drag = dragged.current;
      if (!drag) return false;
      const parentId = drag.type === 'folder' ? drag.item.parentId : drag.item.folderId;
      if ((parentId || null) === destinationId) return false;
      return !destinationId || getFolderDestinations(folders, drag.type === 'folder' ? drag.item.id : null)
        .some(item => item.id === destinationId);
    };
    return {
      onDragOver: event => {
        if (!canDrop()) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
        setDropTarget(destinationId);
      },
      onDragLeave: event => {
        if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
          setDropTarget(current => current === destinationId ? undefined : current);
        }
      },
      onDrop: event => {
        if (!canDrop()) return;
        event.preventDefault();
        event.stopPropagation();
        applyMove(dragged.current.item, dragged.current.type, destinationId);
        endDragging();
        notify('선택한 폴더로 옮겼어요.');
      },
    };
  }

  const destinations = dialog?.kind === 'move' ? getFolderDestinations(folders, dialog.type === 'folder' ? dialog.item.id : null) : [];
  const hasContents = visibleFolders.length > 0 || visibleNotes.length > 0;
  return <div className={`notes-workspace${note ? ' has-note' : ''}`}>
    <section className="notes-browser" aria-label="노트 폴더 탐색" tabIndex={-1}
      onContextMenu={event => showContextMenu(event, [
        { label: '새 폴더', icon: FolderPlus, action: startNewFolder },
        { label: '새 노트', icon: NotebookPen, action: newNote },
      ])}>
      <div className="notes-browser-heading">
        <h1>노트</h1>
        <div className="notes-browser-actions">
          <button className="subtle-button" onClick={startNewFolder}><FolderPlus size={17}/>새 폴더</button>
          <button className="primary-button" onClick={newNote}><Plus size={17}/>새 노트</button>
        </div>
      </div>
      <label className="notes-browser-search"><Search size={17}/><input aria-label="노트 검색" placeholder="노트와 폴더 검색" value={query}
        onChange={event => setQuery(event.target.value)}/></label>
      <nav className="notes-breadcrumb" aria-label="폴더 경로">
        <button type="button" aria-current={!folderId ? 'page' : undefined} onClick={() => openFolder(null)}
          className={dropTarget === null ? 'drop-target' : undefined} {...dropEvents(null)}><Folder size={15}/>노트</button>
        {path.map(item => <React.Fragment key={item.id}>
          <ChevronRight size={14} aria-hidden="true"/>
          <button type="button" aria-current={folderId === item.id ? 'page' : undefined} title={item.title}
            className={dropTarget === item.id ? 'drop-target' : undefined} onClick={() => openFolder(item.id)} {...dropEvents(item.id)}>
            {item.title}
          </button>
        </React.Fragment>)}
      </nav>
      {visibleFolders.length > 0 && <section className="notes-section" aria-label="폴더">
        <h2>폴더</h2>
        <div className="notes-folders-grid">{visibleFolders.map(item => <div key={item.id}
          className={`notes-folder-card${dropTarget === item.id ? ' drop-target' : ''}`}
          onContextMenu={event => folderMenu(event, item)} {...dropEvents(item.id)}>
          <button className="notes-folder-open" aria-label={`폴더 열기: ${item.title}`} draggable
            onDragStart={event => startDragging(event, item, 'folder')} onDragEnd={endDragging}
            onClick={() => openFolder(item.id)}>
            <span className="notes-folder-icon"><Folder size={23} strokeWidth={1.7}/></span>
            <span className="notes-item-text"><strong title={item.title}>{item.title}</strong>
              {search && <small>{folderLabel(item.parentId)}</small>}</span>
          </button>
          <IconButton icon={Ellipsis} label={`${item.title} 메뉴`} onClick={event => folderMenu(event, item)}/>
        </div>)}</div>
      </section>}
      {visibleNotes.length > 0 && <section className="notes-section" aria-label="노트 목록">
        <h2>노트</h2>
        <div className="notes-file-list">{visibleNotes.map(item => <div key={item.id}
          className={`notes-file-row${item.id === note?.id ? ' selected' : ''}`} onContextMenu={event => noteMenu(event, item)}>
          <button className="notes-file-open" aria-label={`노트 열기: ${titleOf(item)}`} draggable
            onDragStart={event => startDragging(event, item, 'note')} onDragEnd={endDragging} onClick={() => openNote(item)}>
            <span className="notes-file-icon"><NotebookPen size={18} strokeWidth={1.7}/></span>
            <span className="notes-item-text"><strong title={titleOf(item)}>{titleOf(item)}</strong>
              {search && <small>{folderLabel(item.folderId)}</small>}</span>
            {item.date && <time dateTime={item.date}>{item.date}</time>}
          </button>
          <IconButton icon={Ellipsis} label={`${titleOf(item)} 메뉴`} onClick={event => noteMenu(event, item)}/>
        </div>)}</div>
      </section>}
      {!hasContents && <div className="notes-directory-empty">
        <Folder size={32} strokeWidth={1.5}/>
        <p>{search ? '검색 결과가 없어요.' : '이 폴더가 비어 있어요.'}</p>
      </div>}
    </section>
    {note && <section className="notes-editor-panel" aria-label="노트 편집"
      onContextMenu={event => noteMenu(event, note)}>
      <div className="notes-editor-toolbar">
        <button className="text-button" onClick={() => setNoteId(null)}><ArrowLeft size={16}/>노트 목록으로</button>
        <IconButton icon={Ellipsis} label="현재 노트 메뉴" onClick={event => noteMenu(event, note)}/>
      </div>
      <input className="notes-editor-title" aria-label="노트 제목" value={note.title}
        onChange={event => changeNote(note, { title: event.target.value })}/>
      {editing || !body ? <textarea className="note-prose-input" aria-label="노트 본문" value={body} rows={8}
        placeholder="핵심만 간단히 적어 보세요."
        onChange={event => changeNote(note, { nodes: [{ id: note.nodes[0]?.id || uid(), depth: 0, text: event.target.value }] })}/>
        : <div className="markdown note-prose"><AssistantMarkdown sources={noteSourceSlots(availableSources)}
          onSource={source => setReader({ ...noteSourceLocation(source), jump: uid() })}>{body}</AssistantMarkdown></div>}
      <NoteSources sources={note.sources} documents={documents} onOpen={setReader}/>
      <div className="note-prose-actions">
        {body && <button className="text-button" onClick={() => setEditing(!editing)}>{editing ? '미리보기' : '편집'}</button>}
        {body && <button className="text-button" onClick={() => createChat(`다음 노트에 대해 함께 이야기해 주세요. 제목: "${note.title}"\n${body}`)}><MessageSquare size={15}/>이 노트로 질문</button>}
      </div>
    </section>}
    {dialog && <Dialog title={dialog.kind === 'move' ? '폴더로 옮기기' : dialog.kind === 'rename' ? '이름 바꾸기' : '새 폴더'}
      onClose={() => setDialog(null)}>
      <form onSubmit={submitDialog}>
        {dialog.kind === 'move' ? <label className="form-label notes-move-label">옮길 폴더
          <select value={dialog.value} onChange={event => setDialog({ ...dialog, value: event.target.value })}>
            <option value="">노트 최상위</option>
            {destinations.map(item => <option value={item.id} key={item.id}>{folderLabel(item.id)}</option>)}
          </select>
        </label> : <label className="form-label">{dialog.type === 'note' ? '노트 제목' : '폴더 이름'}
          <input autoFocus required value={dialog.value} maxLength={dialog.type === 'note' ? undefined : 80}
            onChange={event => setDialog({ ...dialog, value: event.target.value })}/>
        </label>}
        {nameTaken && <p className="muted">이 위치에 같은 이름의 폴더가 있어요.</p>}
        <div className="modal-footer"><button className="primary-button"
          disabled={dialog.kind === 'move' ? (dialog.value || null) === dialog.parentId : !dialog.value.trim() || nameTaken}>
          {dialog.kind === 'move' ? '이동' : dialog.kind === 'rename' ? '저장' : '폴더 만들기'}
        </button></div>
      </form>
    </Dialog>}
  </div>;
}
