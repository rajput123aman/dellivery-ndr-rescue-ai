import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

const paths = {
  grid: 'M3 3h8v8H3z M13 3h8v8h-8z M3 13h8v8H3z M13 13h8v8h-8z',
  chat: 'M21 11a8 8 0 0 1-8 8H8l-5 3 1.5-5A8 8 0 1 1 21 11z',
  chart: 'M4 20V4 M4 20h17 M8 16v-4 M13 16V7 M18 16V9',
  file: 'M6 3h8l5 5v13H6z M14 3v6h5 M9 13h7 M9 17h7',
  box: 'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  refresh: 'M20 7v5h-5 M4 17v-5h5 M5 9a8 8 0 0 1 14-2l1 5 M19 15a8 8 0 0 1-14 2l-1-5',
  search: 'M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  arrow: 'M5 12h14 M14 7l5 5-5 5',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z M12 6v6l4 3',
  check: 'M4 12l5 5L20 6',
  alert: 'M12 3L2 21h20z M12 9v5 M12 17h.01',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21v-2a8 8 0 0 1 16 0v2',
  send: 'M3 3l18 9-18 9 4-9z M7 12h14',
  layers: 'M12 3l10 5-10 5L2 8z M2 12l10 5 10-5 M2 16l10 5 10-5',
}
function Icon({ name, size = 20 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>
}
async function api(path, body) {
  const r = await fetch((import.meta.env.VITE_API_BASE || '/api') + path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await r.json()
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed')
  return data
}
const pretty = s => (s || '').toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())
const langs = { en: 'English', hi: 'Hindi', hinglish: 'Hinglish', ta: 'Tamil' }
const statusText = { open: 'Open', scheduled: 'Scheduled', rescued: 'Delivered', updated: 'Address updated', prepaid: 'Prepaid', rto: 'RTO', opted_out: 'Opted out', closed: 'Closed' }
const stamp = value => value ? new Date(value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—'
function Badge({ status }) { return <span className={'badge ' + status}><i />{statusText[status] || pretty(status)}</span> }

function App() {
  const [view, setView] = useState('Overview')
  const [health, setHealth] = useState(null), [stats, setStats] = useState(null)
  const [rows, setRows] = useState([]), [total, setTotal] = useState(0)
  const [selected, setSelected] = useState(null), [detail, setDetail] = useState(null)
  const [filter, setFilter] = useState(''), [query, setQuery] = useState(''), [page, setPage] = useState(1)
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [tab, setTab] = useState('Chat')
  const [input, setInput] = useState(''), [form, setForm] = useState(''), [fields, setFields] = useState({})
  async function load() {
    try {
      const [h, s, list] = await Promise.all([api('/health'), api('/stats'), api('/cases?' + new URLSearchParams({ status: filter, q: query, page }))])
      setHealth(h); setStats(s); setRows(list.data); setTotal(list.total)
      if (!selected && list.data.length) setSelected(list.data[0].id)
    } catch (e) { setError(e.message) }
  }
  async function loadDetail(id) {
    if (!id) return
    try { setDetail(await api('/cases/' + encodeURIComponent(id))) } catch (e) { setError(e.message) }
  }
  useEffect(() => { const timer = setTimeout(load, 180); return () => clearTimeout(timer) }, [filter, query, page])
  useEffect(() => { setDetail(null); setForm(''); setInput(''); setTab('Chat'); loadDetail(selected) }, [selected])
  useEffect(() => {
    const timer = setInterval(() => { if (!busy) { load(); loadDetail(selected) } }, 15000)
    return () => clearInterval(timer)
  }, [selected, filter, query, page, busy])
  async function act(path, body = {}) {
    setBusy(true); setError('')
    try {
      await api('/cases/' + encodeURIComponent(selected) + '/' + path, body)
      setInput(''); setForm(''); setFields({})
      await load(); await loadDetail(selected)
    } catch (e) { setError(e.message); await loadDetail(selected) }
    finally { setBusy(false) }
  }
  async function sync() {
    setError('')
    if (health?.demo) { await load(); await loadDetail(selected); return }
    try { await api('/sync', {}); await load() } catch (e) { setError(e.message) }
  }
  function chooseView(v) { setView(v); if (v === 'Conversations') { setFilter('open'); setPage(1) } else if (v === 'Overview') { setFilter(''); setPage(1) } }
  function submit(e) {
    e.preventDefault()
    if (form === 'address') act('turn', { text: 'Address details submitted', address: fields })
    else if (form === 'slot') act('turn', { text: 'Delivery slot requested', date: fields.date, slot: fields.slot })
    else if (input.trim()) act(detail?.mode === 'human' ? 'desk-message' : 'turn', { text: input.trim() })
  }
  const canChat = detail && detail.status === 'open' && !detail.opted_out
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><Icon name="box" size={25} /></div><div><strong>Dellivery</strong><small>Rescue AI</small></div></div>
      <div className="side-label">WORKSPACE</div>
      <nav>{[['Overview','grid'],['Conversations','chat'],['Insights','chart'],['Discovery','file']].map(([v, icon]) =>
        <button key={v} className={view === v ? 'nav active' : 'nav'} onClick={() => chooseView(v)}><Icon name={icon} />{v}</button>)}</nav>
      <div className="side-bottom"><div className="side-avatar"><Icon name="user" size={18} /></div><div><b>Operations desk</b><small>Workspace</small></div></div>
    </aside>
    <main>
      <header className="topbar"><div className="crumb">Workspace <span>/</span> <b>{view}</b></div>
        <div className="environment"><i />{health?.demo ? 'Local demo' : health ? 'TMS configured' : 'Connecting'}</div></header>
      <div className="content">
        {error && <div className="error" role="alert">{error}<button onClick={() => setError('')}>Dismiss</button></div>}
        {health?.sync?.last_error && <div className="error" role="alert">TMS sync: {health.sync.last_error}</div>}
        {(view === 'Overview' || view === 'Conversations') && <>
          <div className="heading"><div><div className="eyebrow">OPERATIONS WORKSPACE</div><h1>{view === 'Overview' ? 'NDR rescue overview' : 'Conversations'}</h1><p>Monitor delivery recovery and work with customers in one place.</p></div>
            <button className="outline" onClick={sync}><Icon name="refresh" size={16} />{health?.demo ? 'Refresh' : 'Sync TMS'}</button></div>
          {view === 'Overview' && <div className="metrics">
            {[['Total NDRs',stats?.total,'box','blue'],['Open cases',stats?.open,'clock','amber'],['Rescued',stats?.rescued,'check','green'],['RTO',stats?.rto,'alert','rose']].map(([label, val, icon, color]) =>
              <div className="metric" key={label}><div className={'metric-icon ' + color}><Icon name={icon} /></div><div className="metric-label">{label}</div><strong>{val ?? '—'}</strong></div>)}
          </div>}
          {view === 'Overview' && <div className="metrics secondary-metrics">
            {[['Contacted',stats?.contacted,'chat','blue'],['Resolved',stats?.resolved,'check','green'],['Rescued rate',stats ? stats.rescued_percent + '%' : '—','chart','green'],['Median resolution',stats?.median_resolution_minutes == null ? '—' : stats.median_resolution_minutes + ' min','clock','amber']].map(([label,val,icon,color]) =>
              <div className="metric" key={label}><div className={'metric-icon ' + color}><Icon name={icon} /></div><div className="metric-label">{label}</div><strong>{val ?? '—'}</strong></div>)}
          </div>}
          <div className="workspace-grid">
            <section className="panel cases-panel"><div className="panel-title"><div><div className="eyebrow">CASE QUEUE</div><h2>Shipment cases</h2></div><span className="count">{total}</span></div>
              <div className="filters"><label className="search"><Icon name="search" size={17} /><input value={query} placeholder="Search AWB or brand" onChange={e => { setQuery(e.target.value); setPage(1) }} /></label>
                <select aria-label="Filter status" value={filter} onChange={e => { setFilter(e.target.value); setPage(1) }}><option value="">All statuses</option>{Object.entries(statusText).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></div>
              <div className="table-wrap"><table><thead><tr><th>Shipment</th><th>Reason</th><th>Status</th><th></th></tr></thead><tbody>
                {rows.map(c => <tr key={c.id} className={selected === c.id ? 'selected' : ''} onClick={() => setSelected(c.id)} tabIndex={0} onKeyDown={e => { if (e.key === 'Enter') setSelected(c.id) }}>
                  <td><b>{c.awb}</b><small>{c.brand}</small></td><td>{pretty(c.reason)}</td><td><Badge status={c.status} /></td><td><Icon name="arrow" size={15} /></td></tr>)}
              </tbody></table>{!rows.length && <div className="empty">No matching cases.</div>}</div>
              <div className="pagination"><span>Page {page} of {Math.max(1, Math.ceil(total / 30))}</span><div><button disabled={page === 1} onClick={() => setPage(page-1)}>Prev</button><button disabled={page*30 >= total} onClick={() => setPage(page+1)}>Next</button></div></div>
            </section>
            <section className="panel chat-panel">
              <div className="chat-head"><div className="chat-avatar"><Icon name="chat" size={21} /></div><div><div className="eyebrow">CASE WORKSPACE</div><h2>{detail?.awb || 'Select a case'}</h2></div></div>
              {detail ? <>
                <div className="case-meta"><Badge status={detail.status} /><span>{langs[detail.language] || detail.language}</span><span>·</span><span>{detail.mode === 'human' ? 'Desk control' : 'AI agent'}</span></div>
                <div className="tabs">{['Chat','Timeline'].map(t => <button key={t} className={tab === t ? 'chosen' : ''} onClick={() => setTab(t)}>{t}</button>)}</div>
                {tab === 'Chat' ? <>
                  <div className="chat-body">{detail.messages.map((m,i) => <div className={'bubble ' + m.role} key={i}><div className="bubble-role">{m.role === 'customer' ? 'Customer' : m.role === 'desk' ? 'Operations desk' : 'Rescue AI'}</div>{m.text}<time>{stamp(m.at)}</time></div>)}
                    {detail.pending && <div className="pending">Pending · {pretty(detail.pending.kind)} {detail.pending.payload.date || ''} {detail.pending.payload.slot || ''}</div>}</div>
                  {canChat && <div className="composer">
                    {detail.mode === 'agent' && <><div className="composer-label">CUSTOMER SIMULATOR</div><div className="chips">
                      {['Slot','Address','Prepaid','RTO','STOP'].map(x => <button key={x} onClick={() => {
                        if (x === 'Slot' || x === 'Address') { setForm(x.toLowerCase()); setFields({}) }
                        else act('turn', { text: x })
                      }} disabled={busy}>{x}</button>)}</div></>}
                    {form === 'address' && <div className="inline-form">{['line1','landmark','city','pincode'].map(k => <input key={k} placeholder={k === 'line1' ? 'House number and street' : pretty(k)} value={fields[k] || ''} onChange={e => setFields({...fields, [k]: e.target.value})} />)}</div>}
                    {form === 'slot' && <div className="inline-form"><input type="date" value={fields.date || ''} onChange={e => setFields({...fields, date: e.target.value})} /><select value={fields.slot || ''} onChange={e => setFields({...fields, slot: e.target.value})}><option value="">Choose slot</option>{['morning','afternoon','evening'].map(s => <option key={s}>{s}</option>)}</select></div>}
                    <form onSubmit={submit}>{form ? <><button className="primary" disabled={busy || (form === 'slot' ? !fields.date || !fields.slot : !['line1','landmark','city','pincode'].every(k => fields[k]))}>Submit details</button><button type="button" className="plain" onClick={() => setForm('')}>Cancel</button></> :
                      <><input placeholder={detail.mode === 'human' ? 'Message as desk…' : 'Type customer reply…'} value={input} onChange={e => setInput(e.target.value)} /><button className="primary" disabled={busy || !input.trim()} aria-label="Send"><Icon name="send" size={17} /></button></>}</form>
                    <button className="takeover" disabled={busy} onClick={() => act('takeover')}>{detail.mode === 'human' ? 'Resume agent' : 'Take over conversation'}</button>
                  </div>}
                  {!canChat && <div className="closed-note">Conversation closed · {statusText[detail.status]}</div>}
                </> : <div className="timeline">{detail.timeline.map((t,i) => <div className="timeline-item" key={i}><i /><div><b>{t.label}</b><small>{t.source} · {stamp(t.at)}</small></div></div>)}
                  <button className="outline" disabled={busy} onClick={() => act('timeline')}>Refresh shipment timeline</button>
                  {detail.actions.some(a => a.kind === 'opt-out' && a.status === 'failed') && <button className="outline" onClick={() => act('retry-opt-out')}>Retry opt-out</button>}
                  {detail.actions.some(a => a.kind !== 'opt-out' && a.status === 'failed') && <button className="outline" onClick={() => act('retry-action')}>Retry confirmed action</button>}</div>}
              </> : <div className="empty">Select a shipment to view its conversation.</div>}
            </section>
          </div>
        </>}
        {view === 'Insights' && <><div className="heading"><div><div className="eyebrow">PERFORMANCE</div><h1>Rescue insights</h1><p>Current case outcomes and operating estimates.</p></div></div>
          <div className="insight-grid"><section className="panel insight"><h2>Reasons by volume</h2>{Object.entries(stats?.reasons || {}).sort((a,b) => b[1]-a[1]).map(([r,n]) => <div className="bar-row" key={r}><div>{pretty(r)} <b>{n}</b></div><div className="track"><i style={{width: (100*n/(stats.total || 1))+'%'}} /></div></div>)}</section>
          <section className="panel insight"><h2>Cost per rescue</h2><div className="big-number">{stats?.estimated_cost_per_rescue == null ? '—' : '₹' + stats.estimated_cost_per_rescue}</div><p>Estimate based on agent message count and the configured cost per message. Actual billing may differ.</p><h2>Outcomes</h2>{Object.entries(stats?.counts || {}).map(([s,n]) => <div className="outcome" key={s}><Badge status={s} /><b>{n}</b></div>)}</section></div></>}
        {view === 'Discovery' && <><div className="heading"><div><div className="eyebrow">PILOT BRIEF</div><h1>Discovery</h1><p>Requirements and operating constraints from the pilot pack.</p></div></div>
          <section className="panel insight discovery"><h2>Problem</h2><p>About 18% of COD shipments fail on the first attempt. The desk reaches about 35% of customers, often after a return has been marked. Each RTO costs ₹150–200 in freight.</p>
          <h2>Pilot goals</h2><p>Reach customers within 30 minutes, collect a new slot or address, offer prepaid conversion, and record outcomes in TMS. Target RTO below 24%, reattempt success above 70% and median resolution under two hours.</p>
          <h2>Operating rules</h2><p>Use the customer’s language. Respect STOP immediately, allow one reminder, avoid promises of refunds or discounts, and route uncertain cases to the desk. Reattempts are limited to today through three days ahead, excluding Sundays.</p>
          <h2>Integration</h2><p>Poll the paginated feed, respect the 30 requests/minute limit, retry temporary failures with stable write keys and check PIN serviceability before address updates.</p></section></>}
      </div>
    </main>
  </div>
}
createRoot(document.getElementById('root')).render(<App />)
