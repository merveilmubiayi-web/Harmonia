"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { ChatMessage, Conversation, Task } from "@/lib/types";

interface ChatPanelProps { orgId: string; conversation: Conversation; onApprovalsPending: (count: number) => void; }
type DisplayMessage = ChatMessage | { id:string; role:"assistant"; agent_key:string; content:string; created_at:string; local:true };

export function ChatPanel({ orgId, conversation, onApprovalsPending }: ChatPanelProps) {
  const [messages,setMessages]=useState<DisplayMessage[]|null>(null);
  const [input,setInput]=useState("");
  const [sending,setSending]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const [latestTasks,setLatestTasks]=useState<Task[]>([]);
  const bottomRef=useRef<HTMLDivElement>(null);

  useEffect(()=>{
    let active=true; setMessages(null); setError(null); setLatestTasks([]);
    api.listMessages(orgId,conversation.id).then(list=>{if(active)setMessages(list)}).catch(err=>{if(active)setError(err instanceof ApiError?err.message:"Chargement impossible.")});
    return()=>{active=false};
  },[orgId,conversation.id]);

  useEffect(()=>{bottomRef.current?.scrollIntoView({behavior:"smooth"})},[messages,sending,latestTasks]);

  async function handleSend(event:FormEvent){
    event.preventDefault(); const content=input.trim(); if(!content||sending)return;
    const optimistic:DisplayMessage={id:`local-${Date.now()}`,role:"user",agent_key:null,content,created_at:new Date().toISOString()};
    setMessages(prev=>[...(prev||[]),optimistic]); setInput(""); setSending(true); setError(null); setLatestTasks([]);
    try{
      const result=await api.postMessage(orgId,conversation.id,content);
      setMessages(prev=>[...(prev||[]),{id:`local-${Date.now()}-assistant`,role:"assistant",agent_key:"atlas",content:result.message,created_at:new Date().toISOString(),local:true}]);
      setLatestTasks(result.tasks||[]); onApprovalsPending(result.pending_approvals.length);
    }catch(err){setError(err instanceof ApiError?err.message:"Envoi impossible.");}
    finally{setSending(false);}
  }

  return <section className="chat-panel">
    <header className="chat-topbar">
      <div className="chat-avatar">✧</div>
      <div className="chat-heading"><h2>ATLAS · Assistant IA</h2><p>Mission : {conversation.title}</p></div>
      <span className="chat-status">En cours</span>
      <button className="chat-more" type="button" aria-label="Options de conversation" title="Options">⋮</button>
    </header>
    <div className="chat-stream scrollbar-thin">
      {messages===null?<p className="chat-muted">Chargement de la conversation…</p>:messages.length===0?
        <div className="chat-empty"><div className="chat-empty-orb">✧</div><h2>Bonjour, je suis ATLAS.</h2><p>Décrivez une mission ou posez une question pour commencer.</p></div>:
        messages.map(m=><MessageBubble key={m.id} message={m}/>)}
      {latestTasks.length>0&&<div className="mission-result"><h3>Mission générée</h3>{latestTasks.map((task,i)=><div className="mission-task" key={task.id}><span>{i+1}. {task.title}</span><small>{task.status==="completed"?"Terminée":task.status==="running"?"En cours":task.status==="waiting_approval"?"En attente de validation":"À traiter"}</small></div>)}</div>}
      {sending&&<div className="atlas-thinking"><span className="thinking-dot"/> ATLAS coordonne les agents…</div>}
      <div ref={bottomRef}/>
    </div>
    {error&&<div className="chat-error"><div className="error-banner">{error}</div></div>}
    <form onSubmit={handleSend} className="chat-composer">
      <textarea value={input} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();if(input.trim()&&!sending){const form=e.currentTarget.form;if(form)form.requestSubmit()}}}} placeholder="Décrivez une mission ou posez une question…" rows={1} aria-label="Message à ATLAS"/>
      <button type="submit" className="chat-send btn btn-primary" disabled={sending||!input.trim()} aria-label="Envoyer le message">Envoyer</button>
    </form>
    <p className="chat-hint">Entrée pour envoyer · Maj + Entrée pour une nouvelle ligne</p>
  </section>;
}

function MessageBubble({message}:{message:DisplayMessage}){
 const isUser=message.role==="user";
 return <article className={`chat-message ${isUser?"user":"assistant"}`}>
   <div className="chat-message-author">{isUser?"VOUS":"ATLAS"}</div>
   <div className="chat-message-content">{message.content}</div>
 </article>;
}
