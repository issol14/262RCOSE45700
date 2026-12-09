import React, { useState } from 'react';
import { Download, FileText } from 'lucide-react';
import { noteSourceLocation, noteSourceUrl } from './note-sources.js';
import { uid } from './store.js';
import './note-sources.css';

function SourcePreview({ source, available, onOpen }) {
  const [failed, setFailed] = useState(false);
  const label = `${source.name || 'PDF'}, ${source.page}${source.endPage > source.page ? `–${source.endPage}` : ''}쪽`;
  const image = available && !failed && <img src={noteSourceUrl(source, true)} alt={`${label} 인용 부분`} loading="lazy" onError={() => setFailed(true)}/>;
  return <article className="note-source">
    <div className="note-source-heading">
      {available ? <button type="button" className="text-button" onClick={() => onOpen({ ...noteSourceLocation(source), jump: uid() })}>
        <FileText size={15}/> {source.number ? `[${source.number}] ` : ''}{label}
      </button> : <span>{label} · 원본 파일을 찾을 수 없어요</span>}
      {available && <a className="subtle-button" href={noteSourceUrl(source)} download={source.name || '문서.pdf'}>
        <Download size={14}/>PDF 내려받기
      </a>}
    </div>
    {image || (source.text && <p>{source.text}</p>)}
  </article>;
}

export function NoteSources({ sources = [], documents = [], onOpen }) {
  if (!sources.length) return null;
  const available = new Set(documents.map(document => document.id));
  return <section className="note-sources" aria-label="PDF 출처">
    <h3>PDF 출처</h3>
    {sources.map((source, index) => <SourcePreview key={`${source.documentId}-${source.page}-${source.number ?? index}`}
      source={source} available={available.has(source.documentId)} onOpen={onOpen}/>)}
  </section>;
}
