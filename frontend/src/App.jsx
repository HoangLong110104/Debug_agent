import React, { useState } from 'react'
import RepoInput from './components/RepoInput'
import Chat from './components/Chat'
import HarnessDashboard from './components/HarnessDashboard'

export default function App() {
  const [mode, setMode] = useState('harness')
  const [repo, setRepo] = useState(null)
  const [ingestMeta, setIngestMeta] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleIngest(payload) {
    setBusy(true)
    setError('')
    try {
      const isFolderUpload = payload && Array.isArray(payload.folderFiles) && payload.folderFiles.length > 0
      const res = await fetch('/api/ingest', isFolderUpload ? {
        method: 'POST',
        body: (() => {
          const formData = new FormData()
          payload.folderFiles.forEach(file => formData.append('files', file, file.webkitRelativePath || file.name))
          formData.append('repo', 'uploaded-folder')
          return formData
        })()
      } : {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo: payload?.repo || '' })
      })
      const data = await res.json()
      if (!res.ok) {
        throw new Error(data.error || 'Ingest failed')
      }
      if (!data.chunks || data.chunks <= 0) {
        throw new Error('Ingest xong nhưng không tìm thấy file .py nào để lưu vào DB. Hãy kiểm tra lại đường dẫn repo/folder.')
      }
      setRepo(payload?.repo || (isFolderUpload ? 'uploaded-folder' : ''))
      setIngestMeta(data)
    } catch (e) {
      setError(e.message || 'Ingest failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleNewChat() {
    if (!repo) return
    setBusy(true)
    setError('')
    try {
      const res = await fetch('/api/reset-repo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo })
      })
      const data = await res.json()
      if (!res.ok) {
        throw new Error(data.error || 'Reset failed')
      }
      setRepo(null)
      setIngestMeta(null)
    } catch (e) {
      setError(e.message || 'Reset failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="app-root">
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1>Find Bug Agent</h1>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button onClick={() => setMode('harness')} disabled={mode === 'harness'}>
            Harness v2.0
          </button>
          <button onClick={() => setMode('legacy')} disabled={mode === 'legacy'}>
            Legacy RAG Chat
          </button>
        </div>
      </header>
      <main>
        {mode === 'harness' ? (
          <HarnessDashboard />
        ) : !repo ? (
          <RepoInput onSubmit={handleIngest} busy={busy} error={error} />
        ) : (
          <Chat
            repo={repo}
            ingestMeta={ingestMeta}
            busy={busy}
            error={error}
            onBack={() => { setRepo(null); setIngestMeta(null); setError('') }}
            onNewChat={handleNewChat}
          />
        )}
      </main>
    </div>
  )
}
