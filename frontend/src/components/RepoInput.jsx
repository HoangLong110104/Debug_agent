import React, {useState} from 'react'

export default function RepoInput({onSubmit, busy, error}){
  const [path, setPath] = useState('')
  const [folderFiles, setFolderFiles] = useState([])
  const [folderLabel, setFolderLabel] = useState('')

  function handleFolderChange(event){
    const files = Array.from(event.target.files || [])
    setFolderFiles(files)
    setFolderLabel(files.length ? `${files.length} file(s) selected` : '')
  }

  return (
    <div className="panel">
      <h2>Ingest repository / folder</h2>
      <p>Enter a local folder path, choose a folder from your machine, or paste a GitHub repo URL. The agent will ingest it first, then open chat.</p>
      <input value={path} onChange={e=>setPath(e.target.value)} placeholder="Enter local path or GitHub URL" />
      <div className="folder-upload">
        <label>
          <span>Or upload a folder from your machine</span>
          <input type="file" webkitdirectory="true" directory="true" multiple onChange={handleFolderChange} />
        </label>
        {folderLabel ? <div className="helper-text">{folderLabel}</div> : null}
      </div>
      {error ? <div className="error-box">{error}</div> : null}
      <div className="actions">
        <button onClick={()=>onSubmit({ repo: path.trim(), folderFiles })} disabled={busy || (!path.trim() && folderFiles.length === 0)}>
          {busy ? 'Ingesting...' : 'Ingest & Open Chat'}
        </button>
      </div>
    </div>
  )
}
