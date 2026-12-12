import React,{useEffect,useState} from 'react';
import {Printer,Search,RefreshCw,ArrowUpRight,FolderOpen} from 'lucide-react';
import './history.css';

const states={completed:'設備已完成',failed:'列印失敗',cancelled:'已取消',printing:'正在列印',paused:'已暫停',archived:'僅存檔 · 未確認開打',unresolved:'結束狀態待核對'};
const when=t=>t?new Date(t).toLocaleString('zh-TW',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'時間未記錄';
const duration=n=>n==null?'用時未記錄':n<60?`${n} 秒`:`${Math.floor(n/3600)} 小時 ${Math.floor(n%3600/60)} 分`;

export default function History({onNavigate}){
 const [data,setData]=useState(null),[error,setError]=useState(''),[loading,setLoading]=useState(false),[query,setQuery]=useState(''),[filter,setFilter]=useState('all');
 useEffect(()=>{let alive=true,busy=false;const load=async()=>{if(busy)return;busy=true;if(alive)setLoading(true);try{const r=await fetch('/api/history',{cache:'no-store'});if(!r.ok)throw Error('無法讀取列印歷史');const next=await r.json();if(alive){setData(next);setError('')}}catch(e){if(alive)setError(e.message)}finally{busy=false;if(alive)setLoading(false)}};load();const timer=setInterval(load,60000);addEventListener('printlab:refresh',load);return()=>{alive=false;clearInterval(timer);removeEventListener('printlab:refresh',load)}},[]);
 const openSpool = data?.provider === 'openspoolman';
 const items=(data?.items||[]).filter(r=>(openSpool||filter==='all'||filter==='external'&&r.origin==='external'||filter==='linked'&&r.origin==='linked_project'||filter==='issues'&&['failed','cancelled','unresolved'].includes(r.status))&&`${r.name} ${r.project_name||''} ${r.record_id??r.archive_id??''}`.toLowerCase().includes(query.toLowerCase()));
 return <section className="history-page"><header className="page-heading"><div><h1>列印歷史</h1>{openSpool
   ? <a className="text-link" href={data.source_url} target="_blank" rel="noreferrer">開啟 OpenSpoolMan 歷史<ArrowUpRight size={16}/></a>
   : <p>彙集工作台專案與外部列印，包含已被設備記錄捕獲的 Handy、Studio 和螢幕發起的任務。</p>}</div><button className="button secondary" disabled={loading} onClick={()=>dispatchEvent(new Event('printlab:refresh'))}><RefreshCw size={18}/>{loading?'正在讀取':'重新整理記錄'}</button></header>
 {(error||data?.stale)&&<p className="inline-error" role="alert">{error||data.message} {data?.updated_at?`上次成功：${when(data.updated_at)}`:''}</p>}
 {!data&&!error?<p className="muted" role="status">正在讀取列印歷史…</p>:<>
 <div className="history-summary"><div><strong>{data?.counts?.prints??'—'}</strong><span>{openSpool?'OpenSpoolMan 記錄':'已捕獲的列印'}</span></div>{!openSpool&&<><div><strong>{data?.counts?.external??'—'}</strong><span>外部 / 未關聯</span></div><div><strong>{data?.counts?.linked??'—'}</strong><span>關聯工作台專案</span></div><div><strong>{data?.counts?.completed??'—'}</strong><span>設備報告完成</span></div></>}</div>
 <p className="history-coverage">記錄起於 {when(data?.coverage?.from)} · 最近同步 {when(data?.updated_at)}。{openSpool?'列印時間依 OpenSpoolMan 頁面顯示。':'服務執行時每分鐘讀取本機歷史。範圍為 Bambuddy 已捕獲的記錄。檔案照片不一定對應該次重印，設備完成仍需實物驗收。'}</p>
 <div className="collection-toolbar">{!openSpool&&<div className="filter-tabs" aria-label="列印記錄篩選">{[['all','全部記錄'],['external','外部 / 未關聯'],['linked','工作台專案'],['issues','失敗 / 待核對']].map(([id,label])=><button key={id} className={filter===id?'selected':''} aria-pressed={filter===id} onClick={()=>setFilter(id)}>{label}</button>)}</div>}<label className="search-box"><Search size={18}/><input aria-label="搜尋列印歷史" placeholder={openSpool?'搜尋檔名或記錄編號':'搜尋模型、專案或檔案編號'} value={query} onChange={e=>setQuery(e.target.value)}/></label></div>
 <p className="history-count">顯示 {items.length} 條記錄。{!openSpool&&'未關聯記錄可能來自 Handy、Studio 或印表機螢幕，具體發起 App 未核實；僅存檔文件不計入列印次數。'}</p>
 <div className="history-list">{items.map(r=><article className="history-record" key={r.id}>
   {r.archive_photo_url?<div className="history-photo"><img src={r.archive_photo_url} alt="列印檔案照片" loading="lazy"/><span>檔案照片</span></div>:<div className="history-icon"><Printer size={24}/></div>}
   <div className="history-content">
     <div className="history-title"><h2>{r.name}</h2>
       {!openSpool&&<span className={`status ${r.status==='completed'?'positive':['failed','unresolved'].includes(r.status)?'attention':''}`}><span/>{states[r.status]||r.status}{r.progress!=null?` · ${r.progress}%`:''}</span>}
     </div>
     <p className="history-meta">{when(r.started_at||r.created_at)} · {openSpool
       ? <>記錄 #{r.record_id}{r.record_type&&` · ${r.record_type}`}</>
       : <>{duration(r.duration_seconds)} · {r.origin==='linked_project'?'工作台關聯':'外部 / 未關聯'} · 檔案 #{r.archive_id??'未關聯'}</>}</p>
     {!openSpool&&<div className="history-details"><span>{r.has_3mf?'檔案已儲存列印文件':'檔案無模型文件'}</span><span>{r.reported_weight_grams==null?'用料未記錄':`記錄用料 ${r.reported_weight_grams.toFixed(1)} g · 非稱重`}</span></div>}
     <div className="history-links">{r.project_id&&<button className="text-link" onClick={()=>onNavigate(`projects/${r.project_id}`)}><FolderOpen size={16}/>{r.project_name}<ArrowUpRight size={16}/></button>}{r.makerworld_url&&<a className="text-link" href={r.makerworld_url} target="_blank" rel="noreferrer">MakerWorld 模型頁<ArrowUpRight size={16}/></a>}</div>
   </div>
 </article>)}</div>
 {!items.length&&<div className="empty-state"><Printer size={32}/><h3>{query||!openSpool&&filter!=='all'?'沒有符合篩選的記錄':'暫未讀到列印記錄'}</h3></div>}
 </>}
 </section>
}
