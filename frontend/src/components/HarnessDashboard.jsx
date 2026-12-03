import React, { useEffect, useRef, useState } from 'react'

const TERMINAL_STATES = new Set(['COMPLETED', 'NEEDS_REVIEW', 'FAILED', 'CANCELLED', 'TIMED_OUT'])

export default function HarnessDashboard() {
  const [issue, setIssue] = useState('')
  const [repositoryId, setRepositoryId] = useState('.')
  const [stackTrace, setStackTrace] = useState('')
  const [testProfile, setTestProfile] = useState('python_pytest')

  const [task, setTask] = useState(null)
  const [events, setEvents] = useState([])
  const [evidence, setEvidence] = useState([])
  const [executions, setExecutions] = useState([])
  const [usage, setUsage] = useState(null)
  const [selectedHypothesis, setSelectedHypothesis] = useState(null)
  const [elapsedSec, setElapsedSec] = useState(0)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const esRef = useRef(null)

  useEffect(() => {
    if (!task || TERMINAL_STATES.has(task.status)) return
    const timer = setInterval(() => {
      setElapsedSec((s) => s + 1)
    }, 1000)
    return () => clearInterval(timer)
  }, [task])

  useEffect(() => {
    return () => {
      if (esRef.current) {
        esRef.current.close()
      }
    }
  }, [])

  async function refreshTaskDetails(taskId) {
    try {
      const [tRes, evRes, exRes, usRes] = await Promise.all([
        fetch(`/api/debug/tasks/${taskId}`),
        fetch(`/api/debug/tasks/${taskId}/evidence`),
        fetch(`/api/debug/tasks/${taskId}/executions`),
        fetch(`/api/debug/tasks/${taskId}/usage`),
      ])
      if (tRes.ok) setTask(await tRes.json())
      if (evRes.ok) {
        const d = await evRes.json()
        setEvidence(d.evidence || [])
      }
      if (exRes.ok) {
        const d = await exRes.json()
        setExecutions(d.executions || [])
      }
      if (usRes.ok) setUsage(await usRes.json())
    } catch {
      // ignore transient polling errors
    }
  }

  function connectSSE(taskId) {
    if (esRef.current) esRef.current.close()
    const es = new EventSource(`/api/debug/tasks/${taskId}/stream`)
    esRef.current = es

    const handleEvent = (e) => {
      try {
        const parsed = JSON.parse(e.data)
        setEvents((prev) => [...prev, parsed])
        if (parsed.event_type === 'STATE_CHANGED' && parsed.payload?.to_state) {
          const nextState = parsed.payload.to_state
          setTask((prev) => (prev ? { ...prev, status: nextState } : prev))
          if (TERMINAL_STATES.has(nextState)) {
            refreshTaskDetails(taskId)
            es.close()
          }
        }
      } catch {
        // ignore parse errors
      }
    }

    ;[
      'STATE_CHANGED',
      'PLAN_CREATED',
      'RETRIEVAL_COMPLETED',
      'HYPOTHESIS_CREATED',
      'CITATION_VERIFIED',
      'CITATION_REJECTED',
      'TOOL_CALLED',
      'TEST_EXECUTED',
      'CONTEXT_COMPACTED',
      'TASK_COMPLETED',
      'TASK_FAILED',
      'TASK_CANCELLED',
    ].forEach((evName) => es.addEventListener(evName, handleEvent))

    es.onerror = () => {
      refreshTaskDetails(taskId)
    }
  }

  async function handleCreateTask(e) {
    e.preventDefault()
    if (!issue.trim() || !repositoryId.trim()) return
    setSubmitting(true)
    setError('')
    setEvents([])
    setEvidence([])
    setExecutions([])
    setUsage(null)
    setSelectedHypothesis(null)
    setElapsedSec(0)

    try {
      const res = await fetch('/api/debug/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          issue: issue.trim(),
          repository_id: repositoryId.trim(),
          stack_trace: stackTrace.trim() || null,
          test_profile: testProfile,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to create debug task')
      setTask(data)
      connectSSE(data.id)
    } catch (err) {
      setError(err.message || 'Failed to create task')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCancelTask() {
    if (!task) return
    const res = await fetch(`/api/debug/tasks/${task.id}/cancel`, { method: 'POST' })
    if (res.ok) {
      const updated = await res.json()
      setTask(updated)
      refreshTaskDetails(task.id)
    }
  }

  function handleExportJson() {
    if (!task) return
    const blob = new Blob([JSON.stringify({ task, evidence, executions, usage }, null, 2)], {
      type: 'application/json',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `debug-report-${task.id}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  function handleExportMarkdown() {
    if (!task) return
    const report = task.result?.report || {}
    const md = [
      `# Debug Report: ${task.id}`,
      `- **Status:** ${task.status}`,
      `- **Verification:** ${task.result?.verification_status || 'unverified'}`,
      `- **Commit:** ${task.commit_sha || 'N/A'}`,
      `\n## Summary\n${report.summary || 'N/A'}`,
      `\n## Root Cause\n${report.root_cause || 'N/A'}`,
      `\n## Recommended Fixes\n${(report.recommended_fixes || []).map((f) => `- ${f}`).join('\n')}`,
    ].join('\n')
    const blob = new Blob([md], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `debug-report-${task.id}.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  const hypotheses = task?.result?.hypotheses || []
  const verificationStatus = task?.result?.verification_status || 'unverified'

  return (
    <div className="harness-dashboard">
      <form className="task-form" onSubmit={handleCreateTask}>
        <h2>New Debug Task (Agent Harness v2.0)</h2>
        <div className="form-row">
          <label>
            Repository Path / ID
            <input
              value={repositoryId}
              onChange={(e) => setRepositoryId(e.target.value)}
              placeholder="e.g. G:\path\to\repo"
              required
            />
          </label>
          <label>
            Test Profile
            <select value={testProfile} onChange={(e) => setTestProfile(e.target.value)}>
              <option value="python_pytest">python_pytest</option>
              <option value="python_unittest">python_unittest</option>
              <option value="ruff_check">ruff_check</option>
            </select>
          </label>
        </div>
        <label>
          Issue Description
          <textarea
            rows={3}
            value={issue}
            onChange={(e) => setIssue(e.target.value)}
            placeholder="Describe the bug or error..."
            required
          />
        </label>
        <label>
          Stack Trace (Optional)
          <textarea
            rows={3}
            value={stackTrace}
            onChange={(e) => setStackTrace(e.target.value)}
            placeholder="Paste traceback here..."
          />
        </label>
        <button type="submit" disabled={submitting}>
          {submitting ? 'Starting Task...' : 'Run Debug Harness'}
        </button>
        {error && <div className="error-box">{error}</div>}
      </form>

      {task && (
        <div className="task-workspace">
          {/* 1. Task Header & Live Timeline */}
          <section className="panel">
            <div className="panel-header">
              <div>
                <strong>Task:</strong> <code>{task.id}</code> |{' '}
                <span className={`badge status-${task.status}`}>{task.status}</span> |{' '}
                <span>Commit: {task.commit_sha ? task.commit_sha.slice(0, 8) : 'N/A'}</span> |{' '}
                <span>Elapsed: {elapsedSec}s</span>
              </div>
              <div className="actions">
                {!TERMINAL_STATES.has(task.status) && (
                  <button type="button" className="danger-btn" onClick={handleCancelTask}>
                    Cancel Task
                  </button>
                )}
                <button type="button" onClick={handleExportJson}>Export JSON</button>
                <button type="button" onClick={handleExportMarkdown}>Export MD</button>
              </div>
            </div>
            <h3>Live Timeline</h3>
            <ul className="timeline-list">
              {events.map((ev, idx) => (
                <li key={ev.id || idx}>
                  <span className="ev-type">{ev.event_type}</span>{' '}
                  <span className="ev-step">[{ev.step_name}]</span>{' '}
                  <code>{JSON.stringify(ev.payload)}</code>
                </li>
              ))}
            </ul>
          </section>

          {/* 2. Evidence & Hypothesis Explorer */}
          <section className="panel">
            <h3>
              Evidence &amp; Hypothesis Explorer{' '}
              <span className={`badge ver-${verificationStatus}`}>{verificationStatus}</span>
            </h3>
            <div className="split-grid">
              <div>
                <h4>Hypotheses ({hypotheses.length})</h4>
                {hypotheses.map((h) => (
                  <div
                    key={h.hypothesis_id}
                    className={`hypo-card ${selectedHypothesis?.hypothesis_id === h.hypothesis_id ? 'active' : ''}`}
                    onClick={() => setSelectedHypothesis(h)}
                  >
                    <strong>{h.hypothesis_id}</strong> (conf: {h.confidence})
                    <p>{h.root_cause}</p>
                  </div>
                ))}
              </div>
              <div>
                <h4>Retrieved Evidence ({evidence.length})</h4>
                {(selectedHypothesis?.citations || []).map((c, i) => (
                  <div key={i} className="citation-chip">
                    Verified Citation: {c.file_path}:{c.line_start}-{c.line_end}
                  </div>
                ))}
                {evidence.map((ev) => (
                  <div key={ev.id} className="evidence-card">
                    <div className="ev-meta">
                      {ev.file_path}:{ev.line_start}-{ev.line_end} (score: {ev.rerank_score})
                    </div>
                    <pre>{ev.content}</pre>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* 3. Sandbox Execution Console */}
          <section className="panel">
            <h3>Sandbox Execution Console ({executions.length})</h3>
            {executions.map((ex) => (
              <div key={ex.id} className="exec-card">
                <div>
                  <strong>{ex.command_id || ex.tool_name}</strong> | exit={ex.exit_code} |{' '}
                  {ex.duration_ms}ms {ex.is_truncated ? '(truncated)' : ''}
                </div>
                <pre>{ex.output_summary}</pre>
              </div>
            ))}
          </section>

          {/* 4. Metrics & Token Breakdown */}
          {usage && (
            <section className="panel">
              <h3>Metrics &amp; Token Breakdown</h3>
              <p>
                Total Tokens: <strong>{usage.total_tokens}</strong> (Prompt: {usage.total_prompt_tokens},
                Completion: {usage.total_completion_tokens}) | Latency: {usage.total_duration_ms}ms |
                Schema Repairs: {usage.total_repair_attempts}
              </p>
              <table className="metrics-table">
                <thead>
                  <tr>
                    <th>Step</th>
                    <th>Model</th>
                    <th>Prompt</th>
                    <th>Completion</th>
                    <th>Duration (ms)</th>
                    <th>Repairs</th>
                  </tr>
                </thead>
                <tbody>
                  {(usage.steps || []).map((s, i) => (
                    <tr key={i}>
                      <td>{s.step_name}</td>
                      <td>{s.model_name}</td>
                      <td>{s.prompt_tokens}</td>
                      <td>{s.completion_tokens}</td>
                      <td>{s.duration_ms}</td>
                      <td>{s.repair_attempts}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
