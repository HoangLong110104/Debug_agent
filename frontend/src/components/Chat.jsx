import React, {useState, useEffect, useRef} from 'react'

export default function Chat({repo, ingestMeta, onBack, onNewChat, busy, error}){
  const [messages, setMessages] = useState([
    {role: 'system', text: `Chat connected to repo: ${repo}`}
  ])
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(false)
  const listRef = useRef()

  useEffect(()=>{
    listRef.current?.scrollIntoView({behavior:'smooth', block:'end'})
  },[messages])

  async function send(){
    if(!text.trim()) return
    const userMsg = {role:'user', text:text.trim()}
    setMessages(m=>[...m, userMsg])
    setText('')
    setLoading(true)
    // call backend API if exists, otherwise show placeholder
    try{
      const res = await fetch('/api/chat', {
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({repo, message: userMsg.text})
      })
      if(res.ok){
        const data = await res.json()
        setMessages(m=>[...m, {role:'assistant', text: data.answer || 'No answer'}])
      }else{
        // fallback mock
        setMessages(m=>[...m, {role:'assistant', text: 'Assistant (mock): I searched the repo and found candidate locations.'}])
      }
    }catch(e){
      setMessages(m=>[...m, {role:'assistant', text: 'Assistant (offline): preview only. No backend configured.'}])
    }
    setLoading(false)
  }

  return (
    <div className="chat-root">
      <div className="chat-header">
        <button onClick={onBack}>◀ Back</button>
        <div>Repo: <strong>{repo}</strong></div>
        <button className="ghost-button" onClick={onNewChat} disabled={busy}>
          {busy ? 'Clearing...' : 'Tạo chat mới'}
        </button>
      </div>
      <div className="chat-meta">
        <div className="meta-chip">Ingest completed</div>
        {ingestMeta ? (
          <div className="meta-chip">{ingestMeta.chunks} chunks / {ingestMeta.files} files</div>
        ) : null}
      </div>
      {error ? <div className="error-box">{error}</div> : null}
      <div className="chat-body">
        {messages.map((m,i)=> (
          <div key={i} className={`msg ${m.role}`}>
            <div className="msg-role">{m.role}</div>
            <pre className="msg-text">{m.text}</pre>
          </div>
        ))}
        <div ref={listRef} />
      </div>
      <div className="chat-input">
        <textarea value={text} onChange={e=>setText(e.target.value)} placeholder="Paste error or stack trace here..." />
        <div className="input-actions">
          <button onClick={send} disabled={loading}>Send</button>
        </div>
      </div>
    </div>
  )
}
