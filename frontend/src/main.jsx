import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'
async function api(path, body, method = body ? 'POST' : 'GET') {
  const token = sessionStorage.getItem('token')
  const res = await fetch(BASE + path, { method, body: body && JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) } })
    .catch(() => { throw Error('Cannot reach the server. Check that the API is running.') })
  const data = await res.json()
  if (!res.ok) throw Error(data.error?.message || 'Request failed')
  return data
}

function Form({ fields, label, onSubmit }) {
  return <form onSubmit={e => { e.preventDefault()
    onSubmit(Object.fromEntries([...new FormData(e.target)].filter(([, v]) => v !== ''))) }}>
    {fields.map(([name, text, type = 'text', optional]) =>
      <label key={name}>{text}<input name={name} type={type} step="any" required={!optional} /></label>)}
    <button>{label}</button>
  </form>
}

function List({ path, version, render }) {
  const [state, set] = useState({}), [offset, setOffset] = useState(0)
  useEffect(() => {
    let live = true; set({})
    api(`${path}${path.includes('?') ? '&' : '?'}limit=20&offset=${offset}`)
      .then(items => live && set({ items }), e => live && set({ error: e.message }))
    return () => { live = false }
  }, [path, version, offset])
  if (state.error) return <p role="alert">{state.error}</p>
  if (!state.items) return <p>Loading…</p>
  return <>
    {state.items.length ? <ul>{state.items.map(i => <li key={i.id}>{render(i)}</li>)}</ul> : <p>Nothing to show.</p>}
    {offset > 0 && <button onClick={() => setOffset(offset - 20)}>Previous</button>}
    {state.items.length === 20 && <button onClick={() => setOffset(offset + 20)}>Next</button>}
  </>
}

const dates = [['start_date', 'Start', 'date'], ['end_date', 'End (return day)', 'date']]

function App() {
  const [role, setRole] = useState(sessionStorage.getItem('role'))
  const [msg, setMsg] = useState(''), [version, setVersion] = useState(0)
  const [search, setSearch] = useState({}), [cats, setCats] = useState([])
  useEffect(() => { api('/categories').then(setCats, e => setMsg(e.message)) }, [version])
  const run = async (fn, ok) => {
    setMsg('Working…')
    try { await fn(); setMsg(ok); setVersion(v => v + 1) } catch (e) { setMsg(e.message) }
  }
  const login = b => run(async () => {
    const r = await api('/auth/login', b)
    sessionStorage.setItem('token', r.token); sessionStorage.setItem('role', r.role); setRole(r.role)
  }, 'Signed in')
  const catName = id => cats.find(c => c.id === id)?.name
  const book = car => search.start_date
    ? run(() => api('/reservations', { car_id: car, start_date: search.start_date, end_date: search.end_date }), 'Car reserved')
    : setMsg('Search with dates first')

  return <main>
    <h1>DriveEasy Rentals</h1>
    <p role="status">{msg}</p>
    {role ? <button onClick={() => { sessionStorage.clear(); setRole(null); setMsg('Signed out') }}>Sign out ({role})</button> : <>
      <h2>Sign in</h2>
      <Form label="Sign in" onSubmit={login} fields={[['email', 'Email', 'email'], ['password', 'Password', 'password']]} />
      <h2>Register</h2>
      <Form label="Create account" onSubmit={b => run(() => api('/auth/register', b), 'Account created. Sign in above.')}
        fields={[['name', 'Name'], ['email', 'Email', 'email'], ['phone', 'Phone', 'tel'], ['password', 'Password (8+)', 'password']]} />
    </>}

    <h2>Cars</h2>
    <p>Categories: {cats.map(c => `${c.id} ${c.name}`).join(', ') || 'none'}</p>
    <Form label="Search" onSubmit={setSearch} fields={[...dates.map(d => [...d, true]),
      ['category_id', 'Category ID', 'number', true], ['max_price', 'Max price/day', 'number', true]]} />
    <List key={JSON.stringify(search)} path={`/cars?${new URLSearchParams(search)}`} version={version} render={c => <>
      <span>#{c.id} {c.model} ({c.registration}), {catName(c.category_id)}, ₹{c.daily_rate}/day, {c.status}</span>
      {role === 'customer' && <button onClick={() => book(c.id)}>Book</button>}
    </>} />

    {role && <>
      <h2>{role === 'customer' ? 'My reservations' : 'Upcoming reservations'}</h2>
      <List path={role === 'customer' ? '/reservations' : '/reservations?upcoming=true'} version={version} render={r => <>
        <span>#{r.id}: car {r.car_id}, {r.start_date} to {r.end_date}, ₹{r.total}, {r.status}</span>
        {role !== 'staff' && r.status === 'active' &&
          <button onClick={() => run(() => api(`/reservations/${r.id}/cancel`, null, 'POST'), 'Reservation cancelled')}>Cancel</button>}
      </>} />
    </>}

    {role && <>
      <h2>{role === 'customer' ? 'My fines' : 'Fines'}</h2>
      <List path="/fines" version={version} render={f => <>
        <span>#{f.id}: reservation {f.reservation_id}, {f.reason.replace('_', ' ')}, ₹{f.amount}, {f.status}, issued {f.issued_on} {f.note}</span>
        {role !== 'customer' && f.status === 'unpaid' && <>
          <button onClick={() => run(() => api(`/fines/${f.id}`, { status: 'paid' }, 'PATCH'), 'Fine marked paid')}>Mark paid</button>
          {role === 'admin' && <button onClick={() => run(() => api(`/fines/${f.id}`, { status: 'waived' }, 'PATCH'), 'Fine waived')}>Waive</button>}
        </>}
      </>} />
    </>}
    {(role === 'admin' || role === 'staff') && <>
      <h2>Issue a fine</h2>
      <Form label="Issue fine" onSubmit={b => run(() => api('/fines', b), 'Fine issued')}
        fields={[['reservation_id', 'Reservation ID', 'number'], ['amount', 'Amount', 'number'],
          ['reason', 'late_return / damage / cleaning / other'], ['note', 'Note', 'text', true]]} />
      <h2>Update a car</h2>
      <Form label="Update car" onSubmit={({ id, ...b }) => run(() => api(`/cars/${id}`, b, 'PATCH'), 'Car updated')}
        fields={[['id', 'Car ID', 'number'], ['status', 'available / out_of_service', 'text', true],
          ...(role === 'admin' ? [['daily_rate', 'New rate', 'number', true], ['category_id', 'Category ID', 'number', true]] : [])]} />
      <h2>Maintenance</h2>
      <List path="/maintenance" version={version} render={m => <span>Car {m.car_id}: {m.start_date} to {m.end_date} {m.note}</span>} />
    </>}
    {role === 'admin' && <>
      <Form label="Schedule maintenance" onSubmit={b => run(() => api('/maintenance', b), 'Maintenance scheduled')}
        fields={[['car_id', 'Car ID', 'number'], ...dates, ['note', 'Note', 'text', true]]} />
      <h2>Add to fleet</h2>
      <Form label="Add category" onSubmit={b => run(() => api('/categories', b), 'Category added')} fields={[['name', 'Category name']]} />
      <Form label="Add car" onSubmit={b => run(() => api('/cars', b), 'Car added')}
        fields={[['registration', 'Registration'], ['model', 'Model'], ['category_id', 'Category ID', 'number'], ['daily_rate', 'Daily rate', 'number']]} />
    </>}
  </main>
}
createRoot(document.getElementById('root')).render(<App />)
