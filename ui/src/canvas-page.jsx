import React, { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Download, GitBranch, GripVertical, Link2Off, Network, NotebookPen, Pencil, Plus, Search, X } from 'lucide-react';
import { uid } from './store.js';
import { openStudyReport } from './study-report.js';
import './canvas-page.css';

const boardWidth = 1800;
const boardHeight = 1200;
const cardWidth = 260;
const cardHeight = 190;
const cardMaxX = boardWidth - cardWidth - 20;
const cardMaxY = boardHeight - cardHeight - 20;
const clamp = (value, max) => Math.max(0, Math.min(value, max));

function nextCardPosition(cards, requested) {
  const preferred = { x: clamp(requested.x, cardMaxX), y: clamp(requested.y, cardMaxY) };
  const free = ({ x, y }) => cards.every(card => Math.abs(x - card.x) >= cardWidth + 12 || Math.abs(y - card.y) >= cardHeight + 12);
  if (free(preferred)) return preferred;

  const slots = [];
  for (let y = 24; y <= cardMaxY; y += cardHeight + 30) {
    for (let x = 24; x <= cardMaxX; x += cardWidth + 30) {
      const position = { x, y };
      if (free(position)) slots.push(position);
    }
  }
  const distance = position => Math.hypot(position.x - preferred.x, position.y - preferred.y);
  return slots.sort((left, right) => distance(left) - distance(right))[0] || preferred;
}

function CanvasNotePicker({ Dialog, notes, cardCounts, onClose, onSelect }) {
  const [query, setQuery] = useState('');
  const filter = query.trim().normalize('NFKC').toLowerCase();
  const matching = notes.filter(note => `${note.title}\n${note.nodes.map(node => node.text).join('\n')}`.normalize('NFKC').toLowerCase().includes(filter));
  const sections = [
    ['아직 배치하지 않은 노트', matching.filter(note => !cardCounts.has(note.id))],
    ['캔버스에 배치한 노트', matching.filter(note => cardCounts.has(note.id))],
  ];

  return <Dialog title="캔버스에 노트 추가" onClose={onClose}>
    <label className="search-input canvas-note-search"><Search size={17}/><input autoFocus aria-label="추가할 노트 검색" placeholder="제목이나 내용을 검색하세요" value={query} onChange={event => setQuery(event.target.value)}/></label>
    <div className="canvas-note-picker">
      {!matching.length && <p className="muted">{notes.length ? '검색 결과가 없어요.' : '이 작업 공간에 아직 노트가 없어요.'}</p>}
      {sections.filter(([, items]) => items.length).map(([heading, items]) => <section key={heading}>
        <h3>{heading}</h3>
        {items.map(note => {
          const preview = note.nodes.find(node => node.text.trim())?.text;
          return <button type="button" className="canvas-note-choice" key={note.id} onClick={() => onSelect(note)}>
            <NotebookPen size={16}/><span><strong>{note.title || '제목 없는 노트'}</strong>{preview && <small>{preview}</small>}</span>
            {cardCounts.has(note.id) && <small className="canvas-note-count">{cardCounts.get(note.id)}개 배치</small>}<Plus size={16}/>
          </button>;
        })}
      </section>)}
    </div>
  </Dialog>;
}

export function CanvasWorkspace({ state, update, workspace, onCreateNote, onOpenNote, notify, Dialog, IconButton, showContextMenu }) {
  const [linkFrom, setLinkFrom] = useState(null);
  const [pickPosition, setPickPosition] = useState(null);
  const [highlight, setHighlight] = useState(null);
  const drag = useRef(null);
  const board = useRef(null);
  const cards = state.cards.filter(card => card.workspaceId === workspace.id);
  const notes = state.notes.filter(note => note.workspaceId === workspace.id);
  const cardsById = new Map(cards.map(card => [card.id, card]));
  const notesById = new Map(notes.map(note => [note.id, note]));
  const cardCounts = new Map();
  for (const card of cards) cardCounts.set(card.noteId, (cardCounts.get(card.noteId) || 0) + 1);

  useEffect(() => {
    if (highlight) board.current?.querySelector(`[data-card-id="${highlight}"]`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [highlight]);

  function positionOnScreen() {
    const { scrollLeft, scrollTop } = board.current;
    return { x: scrollLeft + 30, y: scrollTop + 30 };
  }

  function openPicker(position = positionOnScreen()) {
    setPickPosition(position);
  }

  function placeNote(note, position) {
    const cardId = uid();
    update(previous => {
      const existing = previous.cards.filter(card => card.workspaceId === workspace.id);
      if (!previous.notes.some(item => item.id === note.id && item.workspaceId === workspace.id)) return previous;
      const card = { id: cardId, workspaceId: workspace.id, noteId: note.id, ...nextCardPosition(existing, position) };
      return { ...previous, cards: [...previous.cards, card] };
    });
    setPickPosition(null);
    setHighlight(cardId);
  }

  function makeNote(position = positionOnScreen()) {
    const note = onCreateNote();
    placeNote(note, position);
    onOpenNote(note);
  }

  function positionAt(event) {
    if (!event.clientX && !event.clientY) return positionOnScreen();
    const { scrollLeft, scrollTop } = board.current;
    const bounds = board.current.getBoundingClientRect();
    return { x: event.clientX - bounds.left + scrollLeft, y: event.clientY - bounds.top + scrollTop };
  }

  function boardMenu(event) {
    const position = positionAt(event);
    showContextMenu(event, [
      { label: '새 노트 만들기', icon: NotebookPen, action: () => makeNote(position) },
      { label: '기존 노트 추가', icon: Plus, action: () => openPicker(position) },
    ]);
  }

  function cardMenu(event, card, note) {
    const position = positionAt(event);
    showContextMenu(event, [
      { label: '노트 열기', icon: ArrowUpRight, disabled: !note, action: () => onOpenNote(note) },
      { label: '이 노트 한 번 더 배치', icon: Plus, disabled: !note, action: () => placeNote(note, position) },
      { label: '다른 카드와 연결', icon: GitBranch, action: () => linkCard(card) },
      { label: '캔버스에서 카드 제거', icon: X, danger: true, action: () => removeCard(card) },
    ]);
  }

  function edgeMenu(event, edge) {
    showContextMenu(event, [
      { label: '연결 이름 바꾸기', icon: Pencil, action: () => renameEdge(edge) },
      { label: '연결 제거', icon: Link2Off, danger: true, action: () => {
        update(previous => ({ ...previous, edges: previous.edges.filter(item => item.id !== edge.id) }));
      } },
    ]);
  }

  function startDrag(event, card) {
    if (event.button !== 0 || event.target.closest('button')) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { id: card.id, clientX: event.clientX, clientY: event.clientY, x: card.x, y: card.y };
  }

  function moveCard(event, card) {
    if (drag.current?.id !== card.id) return;
    const current = drag.current;
    const x = clamp(current.x + event.clientX - current.clientX, cardMaxX);
    const y = clamp(current.y + event.clientY - current.clientY, cardMaxY);
    update(previous => ({ ...previous, cards: previous.cards.map(item => item.id === card.id ? { ...item, x, y } : item) }));
  }

  function linkCard(card) {
    if (!linkFrom) { setLinkFrom(card.id); return; }
    if (linkFrom === card.id) return;
    if (state.edges.some(edge => edge.from === linkFrom && edge.to === card.id)) notify('이미 연결된 카드예요.');
    else update(previous => ({ ...previous, edges: [...previous.edges, { id: uid(), workspaceId: workspace.id, from: linkFrom, to: card.id, label: '연결됨' }] }));
    setLinkFrom(null);
  }

  function removeCard(card) {
    if (linkFrom === card.id) setLinkFrom(null);
    update(previous => ({ ...previous, cards: previous.cards.filter(item => item.id !== card.id), edges: previous.edges.filter(edge => edge.from !== card.id && edge.to !== card.id) }));
  }

  function renameEdge(edge) {
    const label = window.prompt('연결 이름', edge.label);
    if (label !== null) update(previous => ({ ...previous, edges: previous.edges.map(item => item.id === edge.id ? { ...item, label } : item) }));
  }

  return <div className="canvas-page">
    <div className="canvas-toolbar">
      <div className="canvas-toolbar-title"><h2>캔버스</h2><span>빈 곳을 우클릭하면 그 자리에 노트를 놓을 수 있어요.</span></div>
      <button className="subtle-button" onClick={() => makeNote()}><NotebookPen size={16}/>새 노트</button>
      <button className="subtle-button" onClick={() => openPicker()}><Plus size={16}/>노트 추가</button>
      <button className="subtle-button" onClick={() => openStudyReport(state, workspace, notify)}><Download size={16}/>학습 PDF</button>
    </div>
    {linkFrom && <div className="canvas-hint">다른 카드의 ‘연결’을 눌러 주세요.<button onClick={() => setLinkFrom(null)}>취소</button></div>}
    <div className="canvas-scroll" ref={board} tabIndex={0} role="region" aria-label="노트 캔버스" onContextMenu={boardMenu}>
      <div className="canvas-board">
        <svg className="canvas-edges" width={boardWidth} height={boardHeight}>
          <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="var(--green)"/></marker></defs>
          {state.edges.filter(edge => edge.workspaceId === workspace.id).map(edge => {
            const from = cardsById.get(edge.from);
            const to = cardsById.get(edge.to);
            if (!from || !to) return null;
            const startX = from.x + cardWidth;
            const startY = from.y + 90;
            const endX = to.x;
            const endY = to.y + 90;
            const path = `M${startX},${startY} C${startX + 100},${startY} ${endX - 100},${endY} ${endX},${endY}`;
            return <g key={edge.id} tabIndex={0} aria-label={`연결: ${edge.label}`} onContextMenu={event => edgeMenu(event, edge)}>
              <path d={path} markerEnd="url(#arrow)"/>
              <path className="canvas-edge-target" d={path} aria-hidden="true"/>
              <text x={(startX + endX) / 2} y={(startY + endY) / 2 - 10} onClick={() => renameEdge(edge)}>{edge.label}</text>
            </g>;
          })}
        </svg>
        {cards.map(card => {
          const note = notesById.get(card.noteId);
          return <article key={card.id} data-card-id={card.id} className={`canvas-card ${linkFrom === card.id ? 'linking' : ''}`} style={{ left: card.x, top: card.y }} tabIndex={-1} onContextMenu={event => cardMenu(event, card, note)} onPointerDown={event => startDrag(event, card)} onPointerMove={event => moveCard(event, card)} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}>
            <div className="canvas-card-heading"><NotebookPen size={15}/><span>노트</span><GripVertical size={15}/></div>
            <h3>{note?.title || '삭제된 노트'}</h3>
            <p>{note?.nodes.map(node => node.text).join(' ').slice(0, 180)}</p>
            <div className="canvas-card-actions">
              <button disabled={!note} onClick={() => onOpenNote(note)}>노트 열기</button>
              <button onClick={() => linkCard(card)}><GitBranch size={13}/>연결</button>
              <IconButton icon={X} label="캔버스에서 카드 제거" onClick={() => removeCard(card)}/>
            </div>
          </article>;
        })}
      </div>
    </div>
    <div className="canvas-footer"><Network size={15}/>카드 {cards.length}개 <span>연결 이름을 누르면 수정할 수 있어요.</span></div>
    {pickPosition && <CanvasNotePicker Dialog={Dialog} notes={notes} cardCounts={cardCounts} onClose={() => setPickPosition(null)} onSelect={note => placeNote(note, pickPosition)}/>}
  </div>;
}
