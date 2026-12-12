import React, {useEffect, useRef, useState} from 'react';
import {ArrowRight, Check, Copy, X} from 'lucide-react';
import {requestJson} from './request-json';
import './idea.css';

const storageKey = 'printlab-pending-project-v1';
const empty = {name: '', kind: 'functional', purpose: '', note: ''};
let inMemory = null;

// Keep only a submitted, unconfirmed request in this tab. Never auto-submit on restore.
export function pendingIdea() {
  if (window.top !== window.self) return null;
  if (inMemory) return inMemory;
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    if (saved && typeof saved.request_id === 'string' && ['functional', 'sculpture'].includes(saved.kind)
        && ['name', 'purpose', 'note'].every(key => typeof saved[key] === 'string')) return saved;
  } catch { /* Storage may be disabled. */ }
  return null;
}

function remember(record) {
  inMemory = record;
  try {
    if (record) sessionStorage.setItem(storageKey, JSON.stringify(record));
    else sessionStorage.removeItem(storageKey);
    return true;
  } catch {
    return false;
  }
}

function requestId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  if (!globalThis.crypto?.getRandomValues) throw Error('目前瀏覽器無法生成請求編號，請換用其他瀏覽器。');
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, x => x.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

export default function IdeaModal({onClose, onCreated}) {
  const [draft, setDraft] = useState(() => pendingIdea() || empty);
  const [copied, setCopied] = useState(false);
  const [fallback, setFallback] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [volatile, setVolatile] = useState(false);
  const dialog = useRef(null);
  const submitting = useRef(false);
  const topLevel = window.top === window.self;
  const pending = !!draft.request_id;
  const locked = saving || pending;
  const {name, kind, purpose, note} = draft;
  const prompt = `在 PrintLab 新建一個專案：${name.trim()}。
類型：${kind === 'sculpture' ? '造型' : '實用品'}。
用途：${purpose.trim() || '請和我一起明確'}
尺寸、材料或參考：${note.trim() || '待討論'}
請先載入目前 PrintLab 工作空間的 AGENTS.md 和已有專案，核對是否已有對應作品。新作品使用 printlab new "<專案名>" --kind ${kind} 創建，記錄專案 ID、需求和 Review/team.md 分工，再按已確認階段推進外形、建模與預覽。收尾用 printlab handoff 儲存交接。列印按具體任務確認。`;

  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    element.querySelector('[data-first]')?.focus();
    return () => element.close();
  }, []);

  function edit(changes) {
    setDraft({...draft, ...changes});
    setError('');
    setCopied(false);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(true);
    } catch {
      setFallback(true);
    }
  }

  async function create(event) {
    event.preventDefault();
    if (!topLevel || submitting.current || !name.trim()) return;
    if (!/[\p{L}\p{N}]/u.test(name)) {
      setError('請在專案名稱中填寫文字或數字。');
      return;
    }
    submitting.current = true;
    setSaving(true);
    setError('');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const record = pending ? draft : {...draft, request_id: requestId()};
      // Persist before either network request. A lost response may hide a successful save.
      setVolatile(!remember(record));
      setDraft(record);
      const session = await requestJson('/api/prepared/session', {signal: controller.signal});
      const project = await requestJson('/api/projects', {
        method: 'POST', signal: controller.signal,
        headers: {'Content-Type': 'application/json', 'X-PrintLab-CSRF': session.csrf_token},
        body: JSON.stringify({
          request_id: record.request_id, name: name.trim(), kind, summary: purpose.trim(),
          brief: [purpose.trim(), note.trim()].filter(Boolean).join('\n\n'),
        }),
      });
      if (!/^P\d{3,}$/.test(project.id)) throw new TypeError();
      remember(null);
      onCreated(project.id);
    } catch (cause) {
      const interrupted = cause instanceof TypeError || cause.name === 'AbortError';
      setError(interrupted ? '連接中斷，未收到儲存結果。' : cause.message);
    } finally {
      clearTimeout(timeout);
      submitting.current = false;
      setSaving(false);
    }
  }

  function discardRetry() {
    remember(null);
    edit({request_id: undefined});
    setVolatile(false);
  }

  return <dialog className="modal idea-dialog" ref={dialog} aria-labelledby="idea-title"
    onCancel={event => {event.preventDefault(); if (!submitting.current) onClose();}}
    onClick={event => {
      if (event.target !== dialog.current || submitting.current) return;
      const rect = dialog.current.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) onClose();
    }}>
    <div className="modal-heading">
      <h2 id="idea-title">讓一個想法開始</h2>
      <button className="icon-button" aria-label="關閉" disabled={saving} onClick={onClose}><X size={20}/></button>
    </div>
    <form onSubmit={create}>
      <p className="modal-intro">{topLevel
        ? '儲存到本機專案圖冊，或複製需求到對話。尺寸和參考圖可以稍后補充。'
        : '可複製需求到對話。要直接建立專案，請獨立打開工作臺。'}</p>
      <label className="field">想做什麼
        <input data-first={!pending || undefined} value={name} required maxLength={120} readOnly={locked}
          onChange={event => edit({name: event.target.value})} placeholder="例如：桌邊耳機掛鉤"/>
      </label>
      <fieldset className="idea-kind" disabled={locked}>
        <legend>專案類型</legend>
        {[['functional', '實用品'], ['sculpture', '造型']].map(([id, label]) =>
          <label key={id}><input type="radio" name="kind" value={id} checked={kind === id}
            onChange={() => edit({kind: id})}/>{label}</label>)}
      </fieldset>
      <label className="field">它要解決什麼問題
        <textarea value={purpose} readOnly={locked} maxLength={2000} rows={2} onChange={event => edit({purpose: event.target.value})}
          placeholder="怎么使用，放在哪里，需要承受什么……"/>
      </label>
      <label className="field">已知尺寸或參考
        <textarea value={note} readOnly={locked} maxLength={4000} rows={2} onChange={event => edit({note: event.target.value})}
          placeholder="可以稍后在對話中補照片和尺寸"/>
      </label>
      {fallback && <label className="field">複製下面的內容到對話
        <textarea readOnly value={prompt} rows={5} onFocus={event => event.target.select()}/>
      </label>}
      {!saving && (error || pending) && <div className="idea-feedback" role="alert">
        {error && <p>{error}</p>}
        {pending && <>
          <p>重試會沿用原請求。若專案已儲存，會直接打開它。</p>
          {volatile && <p>瀏覽器未允許暫存。請在刷新前重試。</p>}
          <button type="button" className="text-link" onClick={discardRetry}>放棄本次重試，返回編輯</button>
        </>}
      </div>}
      <div className="idea-actions">
        <button type="button" className="button secondary" disabled={!name.trim() || saving} onClick={copy}>
          {copied ? <Check size={16}/> : <Copy size={16}/>}{copied ? '已複製，回到對話貼上' : '複製需求到對話'}
        </button>
        {topLevel && <button type="submit" data-first={pending || undefined} className="button primary" disabled={!name.trim() || saving}>
          {saving ? '正在儲存…' : pending ? '重新連線並重試' : '建立專案'}<ArrowRight size={16}/>
        </button>}
      </div>
      <p className="fine-print">建立專案只儲存需求，不會啟動列印。</p>
    </form>
  </dialog>;
}
