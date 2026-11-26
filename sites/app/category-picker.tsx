'use client';
import {useEffect,useId,useRef,useState} from 'react';
type Category={id:string;name:string;parent_id:string|null;revision:number};
type Props={label:string;value:string;items:Category[];onChange:(id:string)=>void;onSave:(name:string,item?:Category)=>Promise<Category>;canManage:boolean;canAdd?:boolean;emptyLabel?:string;disabled?:boolean};
export function CategoryPicker({label,value,items,onChange,onSave,canManage,canAdd=true,emptyLabel='미지정',disabled=false}:Props){
 const [open,setOpen]=useState(false),[search,setSearch]=useState(''),[edit,setEdit]=useState<Category|null|undefined>(undefined),[draft,setDraft]=useState(''),[saving,setSaving]=useState(false),[error,setError]=useState('');
 const root=useRef<HTMLDivElement>(null),trigger=useRef<HTMLButtonElement>(null),searchInput=useRef<HTMLInputElement>(null),id=useId();
 const selected=items.find(c=>c.id===value),matches=items.filter(c=>c.name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
 function close(){setOpen(false);setEdit(undefined);setError('');}
 useEffect(()=>{if(!open)return;searchInput.current?.focus();const outside=(e:PointerEvent)=>{if(!saving&&!root.current?.contains(e.target as Node))close();};document.addEventListener('pointerdown',outside);return()=>document.removeEventListener('pointerdown',outside);},[open,saving]);
 async function save(){setSaving(true);setError('');try{const result=await onSave(draft.trim(),edit||undefined);if(!edit)onChange(result.id);setEdit(undefined);setSearch('');searchInput.current?.focus();}catch(e){setError((e as Error).message);}finally{setSaving(false);}}
 return <div className="category-picker" ref={root} onKeyDown={e=>{if(e.key==='Escape'&&open){e.stopPropagation();e.preventDefault();if(!saving){close();trigger.current?.focus();}}}}>
  <button type="button" ref={trigger} role="combobox" aria-label={label} aria-expanded={open} aria-haspopup="dialog" aria-controls={id} disabled={disabled||saving} className="category-trigger" onClick={()=>{if(open)close();else{setSearch('');setOpen(true);}}}><span>{selected?.name||emptyLabel}</span><span aria-hidden="true">⌄</span></button>
  {open&&<div className="category-popup" id={id} role="dialog" aria-label={label+' 선택창'}>
   <input ref={searchInput} aria-label={label+' 찾기'} placeholder="분류 검색" value={search} disabled={saving} onChange={e=>setSearch(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();if(edit===undefined&&matches.length===1){onChange(matches[0].id);close();trigger.current?.focus();}}}}/>
   <div className="category-options">
    <button type="button" disabled={saving} onClick={()=>{onChange('');close();trigger.current?.focus();}}>{emptyLabel}</button>
    {matches.map(c=><div className="category-option" key={c.id}><button type="button" aria-pressed={c.id===value} disabled={saving} onClick={()=>{onChange(c.id);close();trigger.current?.focus();}}>{c.name}</button>{canManage&&<button type="button" className="category-rename" aria-label={c.name+' 이름 수정'} disabled={saving} onClick={()=>{setEdit(c);setDraft(c.name);setError('');}}>수정</button>}</div>)}
    {!matches.length&&<p>검색 결과가 없습니다.</p>}
   </div>
   {canManage&&edit===undefined&&<button type="button" className="category-add" disabled={!canAdd||saving} onClick={()=>{setEdit(null);setDraft(search.trim());setError('');}}>+ 새 분류 추가</button>}
   {canManage&&!canAdd&&<small>먼저 상위 브랜드를 선택하세요.</small>}
   {edit!==undefined&&<div className="category-edit"><label>분류 이름<input aria-label={label+' 저장할 이름'} maxLength={60} value={draft} disabled={saving} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();if(draft.trim()&&!saving)void save();}}}/></label><div><button type="button" disabled={saving||!draft.trim()} onClick={()=>void save()}>{saving?'저장 중…':edit?'이름 저장':'추가 · 선택'}</button><button type="button" disabled={saving} onClick={()=>{setEdit(undefined);setError('');}}>취소</button></div></div>}
   {error&&<p role="alert">{error}</p>}
  </div>}
 </div>;
}
