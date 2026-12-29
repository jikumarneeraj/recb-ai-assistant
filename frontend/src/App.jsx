import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  Bot,
  CheckCircle2,
  FileText,
  MessageSquarePlus,
  Pencil,
  Send,
  Trash2,
  Upload,
  User,
  Wrench,
  X,
} from 'lucide-react'

const QUICK_QUESTIONS = [
  'What is the total institute and hostel fee for 1st year?',
  'What are the Odd Semester 2026-27 Academic Calendar dates?',
  'What are the hostel timings, library hours, and Wi-Fi details?',
]

export default function App() {
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content:
        'Welcome! I am the official AI Assistant for Rajkiya Engineering College, Bijnor.\nYou can ask your query here.',
      provider: 'system',
      sources: [],
    },
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [health, setHealth] = useState(null)

  // Admin Notice Upload Modal
  const [showUpload, setShowUpload] = useState(false)
  const [uploadMode, setUploadMode] = useState('file')
  const [uploadFile, setUploadFile] = useState(null)
  const [uploadNote, setUploadNote] = useState('')
  const [uploadText, setUploadText] = useState('')
  const [uploadTitle, setUploadTitle] = useState('')
  const [uploadCategory, setUploadCategory] = useState('Notice')
  const [uploadSession, setUploadSession] = useState('')
  const [adminKey, setAdminKey] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadStatus, setUploadStatus] = useState(null)

  // Manage / Edit Uploaded Notices
  const [manageUnlocked, setManageUnlocked] = useState(false)
  const [noticesList, setNoticesList] = useState([])
  const [loadingNotices, setLoadingNotices] = useState(false)
  const [editingFilename, setEditingFilename] = useState(null)
  const [editingContent, setEditingContent] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)

  // Right-side Feedback Panel
  const [fbType, setFbType] = useState('normal')
  const [fbText, setFbText] = useState('')
  const [fbQuestion, setFbQuestion] = useState('')
  const [fbBotResponse, setFbBotResponse] = useState('')
  const [fbName, setFbName] = useState('')
  const [fbEmail, setFbEmail] = useState('')
  const [fbSubmitting, setFbSubmitting] = useState(false)
  const [fbStatus, setFbStatus] = useState(null)
  const [mobileTab, setMobileTab] = useState('chat')

  // Admin Correction Agent Modal (from chat)
  const [showFixModal, setShowFixModal] = useState(false)
  const [fixInstruction, setFixInstruction] = useState('')
  const [fixLastQ, setFixLastQ] = useState('')
  const [fixLastA, setFixLastA] = useState('')
  const [fixAdminKey, setFixAdminKey] = useState('')
  const [fixPreview, setFixPreview] = useState(null)
  const [fixLoading, setFixLoading] = useState(false)
  const [fixError, setFixError] = useState(null)

  const bottomRef = useRef(null)

  const fetchHealth = async () => {
    try {
      const res = await fetch('/api/health')
      if (res.ok) setHealth(await res.json())
    } catch {
      // backend might be offline
    }
  }

  useEffect(() => {
    fetchHealth()
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const sendMessage = async (textOverride) => {
    const text = (textOverride ?? input).trim()
    if (!text || loading) return

    // Detect /fix or correction: command directly in chat
    const lower = text.toLowerCase()
    if (lower.startsWith('/fix ') || lower.startsWith('correction:') || lower.startsWith('fix this:')) {
      const cleanedInst = text.replace(/^(\/fix|correction:|fix this:)\s*/i, '').trim()
      const lastUser = [...messages].reverse().find((m) => m.role === 'user')
      const lastBot = [...messages].reverse().find((m) => m.role === 'assistant' && m.provider !== 'system')
      if (!textOverride) setInput('')
      openFixModal(cleanedInst, lastUser?.content || '', lastBot?.content || '')
      return
    }

    const userMsg = { role: 'user', content: text }
    const nextMessages = [...messages, userMsg]
    setMessages(nextMessages)
    if (!textOverride) setInput('')
    setLoading(true)

    try {
      const historyPayload = nextMessages
        .filter((m) => m.provider !== 'system')
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content }))

      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, history: historyPayload }),
      })

      const rawText = await res.text()
      let data = {}
      try {
        data = rawText ? JSON.parse(rawText) : {}
      } catch {
        throw new Error('Backend is starting up or returned an invalid response. Please try again in a moment.')
      }
      if (!res.ok) throw new Error(data.detail || 'Server error')

      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: data.answer,
          provider: data.provider,
          confidence: data.confidence,
          sources: data.sources || [],
        },
      ])
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Unable to connect to the backend (${err.message}). Please ensure the FastAPI server is running.`,
          provider: 'error',
          sources: [],
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleUploadSubmit = async (e) => {
    e.preventDefault()
    if (uploading) return
    if (uploadMode === 'file' && !uploadFile) return
    if (uploadMode === 'text' && !uploadText.trim()) return

    setUploading(true)
    setUploadStatus(null)
    try {
      const headers = {}
      if (adminKey.trim()) headers['x-admin-key'] = adminKey.trim()

      let res
      if (uploadMode === 'file') {
        const formData = new FormData()
        formData.append('file', uploadFile)
        if (uploadTitle.trim()) formData.append('title', uploadTitle.trim())
        formData.append('category', uploadCategory)
        if (uploadSession.trim()) formData.append('session', uploadSession.trim())
        if (uploadNote.trim()) formData.append('note', uploadNote.trim())

        res = await fetch('/api/upload-notice', {
          method: 'POST',
          headers,
          body: formData,
        })
      } else {
        headers['Content-Type'] = 'application/json'
        res = await fetch('/api/upload-text', {
          method: 'POST',
          headers,
          body: JSON.stringify({
            title: uploadTitle.trim() || 'College Notice',
            content: uploadText.trim(),
            category: uploadCategory,
            session: uploadSession.trim() || null,
          }),
        })
      }

      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Upload failed')

      setUploadStatus({
        type: 'success',
        text:
          data.status === 'duplicate_skipped'
            ? `Duplicate skipped: Identical notice content already exists (${data.file}).`
            : `Notice "${data.title}" (${data.status}) indexed (${data.chars_extracted} chars, Total Docs: ${data.kb_stats.total_docs})` +
              (data.github_synced
                ? ' & permanently saved to GitHub.'
                : data.github_error
                  ? ` (Local only — GitHub sync failed: ${data.github_error})`
                  : '.'),
      })
      setUploadFile(null)
      setUploadNote('')
      setUploadText('')
      setUploadTitle('')
      setUploadSession('')
      fetchHealth()
    } catch (err) {
      setUploadStatus({ type: 'error', text: err.message })
    } finally {
      setUploading(false)
    }
  }

  const fetchNotices = async (keyOverride) => {
    setLoadingNotices(true)
    setUploadStatus(null)
    try {
      const headers = {}
      const key = (keyOverride ?? adminKey).trim()
      if (key) headers['x-admin-key'] = key

      const res = await fetch('/api/notices', { headers })
      const data = await res.json()
      if (!res.ok) {
        setManageUnlocked(false)
        setNoticesList([])
        throw new Error(data.detail || 'Invalid Admin Key')
      }
      setNoticesList(data.notices || [])
      setManageUnlocked(true)
    } catch (err) {
      setUploadStatus({ type: 'error', text: err.message })
    } finally {
      setLoadingNotices(false)
    }
  }

  const handleOpenEdit = async (filename) => {
    setUploadStatus(null)
    try {
      const headers = {}
      if (adminKey.trim()) headers['x-admin-key'] = adminKey.trim()

      const res = await fetch(`/api/notices/${encodeURIComponent(filename)}`, { headers })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to load notice')
      setEditingFilename(filename)
      setEditingContent(data.content)
    } catch (err) {
      setUploadStatus({ type: 'error', text: err.message })
    }
  }

  const handleSaveEdit = async (e) => {
    e.preventDefault()
    if (!editingFilename || savingEdit) return
    setSavingEdit(true)
    setUploadStatus(null)
    try {
      const headers = { 'Content-Type': 'application/json' }
      if (adminKey.trim()) headers['x-admin-key'] = adminKey.trim()

      const res = await fetch(`/api/notices/${encodeURIComponent(editingFilename)}`, {
        method: 'PUT',
        headers,
        body: JSON.stringify({ content: editingContent }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Update failed')

      setUploadStatus({
        type: 'success',
        text:
          `Notice "${editingFilename}" updated (Total Docs: ${data.kb_stats.total_docs})` +
          (data.github_synced
            ? ' & synced to GitHub.'
            : data.github_error
              ? ` (Local only — GitHub sync failed: ${data.github_error})`
              : '.'),
      })
      setEditingFilename(null)
      setEditingContent('')
      fetchNotices()
    } catch (err) {
      setUploadStatus({ type: 'error', text: err.message })
    } finally {
      setSavingEdit(false)
    }
  }

  const handleDeleteNotice = async (filename) => {
    if (!window.confirm(`Delete "${filename}" from the Knowledge Base?`)) return
    setUploadStatus(null)
    try {
      const headers = {}
      if (adminKey.trim()) headers['x-admin-key'] = adminKey.trim()

      const res = await fetch(`/api/notices/${encodeURIComponent(filename)}`, {
        method: 'DELETE',
        headers,
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Delete failed')

      setUploadStatus({
        type: 'success',
        text:
          `Notice "${filename}" deleted (Total Docs: ${data.kb_stats.total_docs})` +
          (data.github_synced ? ' & removed from GitHub.' : '.'),
      })
      if (editingFilename === filename) {
        setEditingFilename(null)
        setEditingContent('')
      }
      fetchNotices()
    } catch (err) {
      setUploadStatus({ type: 'error', text: err.message })
    }
  }

  const openFixModal = (instruction = '', lastQ = '', lastA = '') => {
    setFixInstruction(instruction)
    setFixLastQ(lastQ)
    setFixLastA(lastA)
    setFixPreview(null)
    setFixError(null)
    setShowFixModal(true)
  }

  const handleProposeFix = async (e) => {
    e.preventDefault()
    if (!fixInstruction.trim() || fixLoading) return
    setFixLoading(true)
    setFixError(null)
    setFixPreview(null)
    try {
      const headers = { 'Content-Type': 'application/json' }
      if (fixAdminKey.trim()) headers['x-admin-key'] = fixAdminKey.trim()

      const res = await fetch('/api/admin/propose-fix', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          instruction: fixInstruction.trim(),
          last_question: fixLastQ,
          last_answer: fixLastA,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Could not propose fix')
      setFixPreview(data)
    } catch (err) {
      setFixError(err.message)
    } finally {
      setFixLoading(false)
    }
  }

  const handleApplyFix = async () => {
    if (!fixPreview || fixLoading) return
    setFixLoading(true)
    setFixError(null)
    try {
      const headers = { 'Content-Type': 'application/json' }
      if (fixAdminKey.trim()) headers['x-admin-key'] = fixAdminKey.trim()

      const res = await fetch('/api/admin/apply-fix', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          changes: (fixPreview.changes || []).map((ch) => ({
            file: ch.file,
            proposed_content: ch.proposed_content,
            summary: ch.summary,
          })),
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to apply fix')

      setShowFixModal(false)
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content:
            `Knowledge base updated across **${data.files.length} file(s)** (${data.files.map((f) => `\`${f}\``).join(', ')})` +
            (data.github_synced ? ' and synced permanently to GitHub.' : '.'),
          provider: 'admin_correction_agent',
          sources: [],
        },
      ])
    } catch (err) {
      setFixError(err.message)
    } finally {
      setFixLoading(false)
    }
  }

  const handleFeedbackSubmit = async (e) => {
    e.preventDefault()
    if (fbSubmitting) return
    setFbSubmitting(true)
    setFbStatus(null)
    try {
      const res = await fetch('/api/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          feedback_type: fbType,
          feedback_text: fbText,
          question: fbQuestion,
          bot_response: fbBotResponse,
          name: fbName,
          email: fbEmail,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to submit feedback')

      setFbStatus({ type: 'success', text: data.message })
      setFbText('')
      setFbQuestion('')
      setFbBotResponse('')
      setFbName('')
      setFbEmail('')
    } catch (err) {
      setFbStatus({ type: 'error', text: err.message })
    } finally {
      setFbSubmitting(false)
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <img src="/recb-logo.jpg" alt="REC Bijnor Logo" className="brand-logo" />
          <div>
            <h1>REC Bijnor AI Assistant</h1>
          </div>
        </div>

        <div className="topbar-actions">
          <button className="upload-btn" onClick={() => setShowUpload(true)}>
            <Upload size={15} />
            <span>Upload Notice</span>
          </button>
        </div>
      </header>

      <div className="mobile-tabs">
        <button
          type="button"
          className={`mobile-tab-btn ${mobileTab === 'chat' ? 'active' : ''}`}
          onClick={() => setMobileTab('chat')}
        >
          <Bot size={15} />
          <span>Chat Assistant</span>
        </button>
        <button
          type="button"
          className={`mobile-tab-btn ${mobileTab === 'feedback' ? 'active' : ''}`}
          onClick={() => setMobileTab('feedback')}
        >
          <MessageSquarePlus size={15} />
          <span>Feedback &amp; Report</span>
        </button>
      </div>

      <div className={`workspace-grid mobile-${mobileTab}`}>
        <div className="chat-pane">
          <main className="chat-container">
            <div className="quick-bar">
              {QUICK_QUESTIONS.map((q) => (
                <button key={q} className="quick-chip" onClick={() => sendMessage(q)}>
                  {q}
                </button>
              ))}
            </div>

            <div className="messages-list">
              {messages.map((msg, idx) => (
                <div key={idx} className={`msg-row ${msg.role}`}>
                  <div className={`avatar ${msg.role}`}>
                    {msg.role === 'user' ? <User size={16} /> : <Bot size={16} />}
                  </div>
                  <div className={`bubble ${msg.role}`}>
                    <div className="markdown-body">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                    </div>

                    {msg.role === 'assistant' && msg.provider !== 'system' && (
                      <div className="meta-bar">
                        {msg.sources?.length > 0 && (
                          <div className="sources-list">
                            {msg.sources.map((s, sIdx) => (
                              <span key={sIdx} className="source-chip">
                                <FileText size={11} />
                                {s.title}
                              </span>
                            ))}
                          </div>
                        )}
                        <button
                          type="button"
                          className="fix-inline-btn"
                          onClick={() => {
                            const prevUser = messages[idx - 1]?.role === 'user' ? messages[idx - 1].content : ''
                            openFixModal('', prevUser, msg.content)
                          }}
                          title="Admin: Fix wrong information in this answer"
                        >
                          <Wrench size={11} />
                          <span>Fix Info</span>
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {loading && (
                <div className="msg-row assistant">
                  <div className="avatar assistant">
                    <Bot size={16} />
                  </div>
                  <div className="bubble assistant typing">
                    Checking verified college records...
                  </div>
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </main>

          <footer className="composer-wrap">
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault()
                sendMessage()
              }}
            >
              <input
                type="text"
                placeholder="Ask a question "
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={loading}
              />
              <button type="submit" disabled={loading || !input.trim()}>
                <Send size={16} />
                <span>Send</span>
              </button>
            </form>
          </footer>
        </div>

        <aside className="feedback-pane">
          <div className="feedback-card">
            <div className="feedback-head">
              <MessageSquarePlus size={18} />
              <h2>Feedback &amp; Report</h2>
            </div>

            <div className="fb-type-tabs">
              <button
                type="button"
                className={`fb-tab ${fbType === 'normal' ? 'active' : ''}`}
                onClick={() => {
                  setFbType('normal')
                  setFbStatus(null)
                }}
              >
                Normal Feedback
              </button>
              <button
                type="button"
                className={`fb-tab ${fbType === 'wrong_answer' ? 'active' : ''}`}
                onClick={() => {
                  setFbType('wrong_answer')
                  setFbStatus(null)
                }}
              >
                Wrong Answer
              </button>
            </div>

            <form onSubmit={handleFeedbackSubmit} className="fb-form">
              {fbType === 'normal' ? (
                <label>
                  Your Feedback
                  <textarea
                    rows={4}
                    placeholder="Share your feedback or suggestions..."
                    value={fbText}
                    onChange={(e) => setFbText(e.target.value)}
                    required
                  />
                </label>
              ) : (
                <>
                  <label>
                    Question Asked
                    <textarea
                      rows={2}
                      placeholder="Copy & paste the question you asked..."
                      value={fbQuestion}
                      onChange={(e) => setFbQuestion(e.target.value)}
                      required
                    />
                  </label>
                  <label>
                    Chatbot Response
                    <textarea
                      rows={3}
                      placeholder="Copy & paste the incorrect response..."
                      value={fbBotResponse}
                      onChange={(e) => setFbBotResponse(e.target.value)}
                      required
                    />
                  </label>
                </>
              )}

              <label>
                Name (Optional)
                <input
                  type="text"
                  placeholder="Your name"
                  value={fbName}
                  onChange={(e) => setFbName(e.target.value)}
                />
              </label>

              <label>
                Email (Optional)
                <input
                  type="email"
                  placeholder="you@example.com"
                  value={fbEmail}
                  onChange={(e) => setFbEmail(e.target.value)}
                />
              </label>

              <p className="fb-note">
                If you would like a reply to your feedback, please provide your email address.
              </p>

              {fbStatus && (
                <div className={`status-box ${fbStatus.type}`}>
                  {fbStatus.type === 'success' && <CheckCircle2 size={15} />}
                  <span>{fbStatus.text}</span>
                </div>
              )}

              <button type="submit" className="fb-submit" disabled={fbSubmitting}>
                {fbSubmitting ? 'Submitting...' : 'Submit Feedback'}
              </button>
            </form>
          </div>
        </aside>
      </div>

      {showUpload && (
        <div
          className="modal-backdrop"
          onClick={() => {
            setShowUpload(false)
            setManageUnlocked(false)
            setEditingFilename(null)
            setNoticesList([])
          }}
        >
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h2>Upload New College Notice / Calendar</h2>
              <button
                className="icon-btn"
                onClick={() => {
                  setShowUpload(false)
                  setManageUnlocked(false)
                  setEditingFilename(null)
                  setNoticesList([])
                }}
              >
                <X size={18} />
              </button>
            </div>
            <p className="modal-sub">
              Upload any notice file (with automatic AI Vision OCR for images &amp; scanned PDFs) or
              paste notice text directly into the Knowledge Base.
            </p>

            <div style={{ display: 'flex', gap: '8px', marginBottom: '12px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="quick-chip"
                style={uploadMode === 'file' ? { background: '#0f294a', color: '#fff' } : {}}
                onClick={() => {
                  setUploadMode('file')
                  setUploadStatus(null)
                }}
              >
                Upload File / Image
              </button>
              <button
                type="button"
                className="quick-chip"
                style={uploadMode === 'text' ? { background: '#0f294a', color: '#fff' } : {}}
                onClick={() => {
                  setUploadMode('text')
                  setUploadStatus(null)
                }}
              >
                Paste Text
              </button>
              <button
                type="button"
                className="quick-chip"
                style={uploadMode === 'manage' ? { background: '#0f294a', color: '#fff' } : {}}
                onClick={() => {
                  setUploadMode('manage')
                  setUploadStatus(null)
                  setManageUnlocked(false)
                  setEditingFilename(null)
                  setNoticesList([])
                }}
              >
                Manage / Edit
              </button>
            </div>

            {uploadMode === 'manage' ? (
              <div className="manage-panel">
                {!manageUnlocked ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      fetchNotices()
                    }}
                    className="upload-form"
                  >
                    <label>
                      Enter Admin Key to View &amp; Manage Notices
                      <input
                        type="password"
                        placeholder="Enter admin key"
                        value={adminKey}
                        onChange={(e) => setAdminKey(e.target.value)}
                        required
                      />
                    </label>
                    {uploadStatus && (
                      <div className={`status-box ${uploadStatus.type}`}>
                        <span>{uploadStatus.text}</span>
                      </div>
                    )}
                    <button type="submit" className="submit-upload" disabled={loadingNotices}>
                      {loadingNotices ? 'Verifying...' : 'Unlock Manage / Edit'}
                    </button>
                  </form>
                ) : editingFilename ? (
                  <form onSubmit={handleSaveEdit} className="upload-form">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <strong style={{ fontSize: '0.84rem' }}>Editing: {editingFilename}</strong>
                      <button
                        type="button"
                        className="quick-chip"
                        onClick={() => {
                          setEditingFilename(null)
                          setEditingContent('')
                        }}
                      >
                        Back to List
                      </button>
                    </div>
                    <textarea
                      rows={10}
                      style={{ padding: '9px 10px', border: '1px solid #cbd5e1', borderRadius: '8px', fontSize: '0.84rem', fontFamily: 'monospace' }}
                      value={editingContent}
                      onChange={(e) => setEditingContent(e.target.value)}
                      required
                    />
                    {uploadStatus && (
                      <div className={`status-box ${uploadStatus.type}`}>
                        {uploadStatus.type === 'success' && <CheckCircle2 size={16} />}
                        <span>{uploadStatus.text}</span>
                      </div>
                    )}
                    <button type="submit" className="submit-upload" disabled={savingEdit}>
                      {savingEdit ? 'Saving & Syncing...' : 'Save Changes'}
                    </button>
                  </form>
                ) : (
                  <div className="notices-list">
                    {loadingNotices ? (
                      <p style={{ fontSize: '0.85rem', color: '#64748b' }}>Loading notices...</p>
                    ) : noticesList.length === 0 ? (
                      <p style={{ fontSize: '0.85rem', color: '#64748b' }}>No uploaded notices found yet.</p>
                    ) : (
                      noticesList.map((n) => (
                        <div key={n.filename} className="notice-item">
                          <div className="notice-info">
                            <strong>{n.title || n.filename}</strong>
                            <span>{n.filename}</span>
                          </div>
                          <div className="notice-actions">
                            <button
                              type="button"
                              className="notice-act-btn edit"
                              title="Edit notice"
                              onClick={() => handleOpenEdit(n.filename)}
                            >
                              <Pencil size={14} />
                            </button>
                            <button
                              type="button"
                              className="notice-act-btn del"
                              title="Delete notice"
                              onClick={() => handleDeleteNotice(n.filename)}
                            >
                              <Trash2 size={14} />
                            </button>
                          </div>
                        </div>
                      ))
                    )}
                    {uploadStatus && (
                      <div className={`status-box ${uploadStatus.type}`} style={{ marginTop: '10px' }}>
                        {uploadStatus.type === 'success' && <CheckCircle2 size={16} />}
                        <span>{uploadStatus.text}</span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <form onSubmit={handleUploadSubmit} className="upload-form">
              <label>
                Notice Title (Optional)
                <input
                  type="text"
                  placeholder="e.g., Even Sem Academic Calendar 2026-27"
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                />
              </label>

              <label>
                Category
                <select value={uploadCategory} onChange={(e) => setUploadCategory(e.target.value)}>
                  <option value="Notice">Notice / Circular</option>
                  <option value="Academics">Academics / Calendar / Time Table</option>
                  <option value="Fees">Fee Structure</option>
                  <option value="Examination">Examination</option>
                  <option value="Hostel">Hostel / Mess</option>
                  <option value="Placement">Training & Placement</option>
                </select>
              </label>

              <label>
                Academic Session / Year (Optional)
                <input
                  type="text"
                  placeholder="e.g., 2026-27 or 2027-28"
                  value={uploadSession}
                  onChange={(e) => setUploadSession(e.target.value)}
                />
              </label>

              {uploadMode === 'file' ? (
                <>
                  <label>
                    Select File (.pdf, .png, .jpg, .md, .txt, .csv)
                    <input
                      type="file"
                      accept=".pdf,.png,.jpg,.jpeg,.webp,.md,.txt,.csv"
                      onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                      required
                    />
                  </label>
                  <label>
                    Additional Note / Context (Optional)
                    <textarea
                      rows={3}
                      style={{ padding: '9px 10px', border: '1px solid #cbd5e1', borderRadius: '8px', fontSize: '0.88rem', fontFamily: 'inherit' }}
                      placeholder="Add any extra note, instructions, or context for this file..."
                      value={uploadNote}
                      onChange={(e) => setUploadNote(e.target.value)}
                    />
                  </label>
                </>
              ) : (
                <label>
                  Paste Notice / Text Content
                  <textarea
                    rows={5}
                    style={{ padding: '9px 10px', border: '1px solid #cbd5e1', borderRadius: '8px', fontSize: '0.88rem', fontFamily: 'inherit' }}
                    placeholder="Paste notice or circular text here..."
                    value={uploadText}
                    onChange={(e) => setUploadText(e.target.value)}
                    required
                  />
                </label>
              )}

              <label>
                Admin Key (Required)
                <input
                  type="password"
                  placeholder="Enter admin key"
                  value={adminKey}
                  onChange={(e) => setAdminKey(e.target.value)}
                  required
                />
              </label>

              {uploadStatus && (
                <div className={`status-box ${uploadStatus.type}`}>
                  {uploadStatus.type === 'success' && <CheckCircle2 size={16} />}
                  <span>{uploadStatus.text}</span>
                </div>
              )}

              <button
                type="submit"
                className="submit-upload"
                disabled={uploading || (uploadMode === 'file' ? !uploadFile : !uploadText.trim())}
              >
                {uploading ? 'Extracting & Indexing...' : 'Upload & Add to Knowledge Base'}
              </button>
              </form>
            )}
          </div>
        </div>
      )}

      {showFixModal && (
        <div className="modal-backdrop" onClick={() => setShowFixModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h2>Admin Correction Agent</h2>
              <button className="icon-btn" onClick={() => setShowFixModal(false)}>
                <X size={18} />
              </button>
            </div>
            <p className="modal-sub">
              Describe what needs to be updated or deleted. The agent will locate the exact record,
              show a diff preview, and update both the live Knowledge Base and GitHub.
            </p>

            <form onSubmit={handleProposeFix} className="upload-form">
              <label>
                Correction Instruction
                <textarea
                  rows={3}
                  placeholder="e.g., Change Rahul to Rohit in the Zonal medal notice, or remove the wrong line..."
                  value={fixInstruction}
                  onChange={(e) => setFixInstruction(e.target.value)}
                  required
                />
              </label>

              <label>
                Admin Key (Required)
                <input
                  type="password"
                  placeholder="Enter admin key"
                  value={fixAdminKey}
                  onChange={(e) => setFixAdminKey(e.target.value)}
                  required
                />
              </label>

              {fixError && (
                <div className="status-box error">
                  <span>{fixError}</span>
                </div>
              )}

              {!fixPreview ? (
                <button type="submit" className="submit-upload" disabled={fixLoading || !fixInstruction.trim()}>
                  {fixLoading ? 'Finding Exact Record...' : 'Preview Change'}
                </button>
              ) : (
                <div className="diff-box">
                  <div className="diff-meta">
                    <strong>Found {fixPreview.total_files} matching file(s) to update:</strong>
                  </div>
                  {(fixPreview.changes || []).map((ch, i) => (
                    <div key={i} style={{ borderTop: i > 0 ? '1px solid #cbd5e1' : 'none', paddingTop: i > 0 ? '8px' : 0 }}>
                      <div className="diff-meta">
                        <strong>File {i + 1}:</strong> <code>{ch.file}</code>
                        <p>{ch.summary}</p>
                      </div>
                      <div className="diff-old" style={{ marginTop: '4px' }}>
                        <strong>Old:</strong>
                        <pre>{ch.old_snippet}</pre>
                      </div>
                      <div className="diff-new" style={{ marginTop: '4px' }}>
                        <strong>New:</strong>
                        <pre>{ch.new_snippet}</pre>
                      </div>
                    </div>
                  ))}
                  <div style={{ display: 'flex', gap: '8px', marginTop: '10px' }}>
                    <button
                      type="button"
                      className="submit-upload"
                      style={{ flex: 1, background: '#16a34a' }}
                      onClick={handleApplyFix}
                      disabled={fixLoading}
                    >
                      {fixLoading ? 'Applying...' : `Confirm & Apply (${fixPreview.total_files})`}
                    </button>
                    <button
                      type="button"
                      className="quick-chip"
                      onClick={() => setFixPreview(null)}
                      disabled={fixLoading}
                    >
                      Edit Instruction
                    </button>
                  </div>
                </div>
              )}
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
