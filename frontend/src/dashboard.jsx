import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, CalendarDays, Camera, Github, MapPin, Plus, UploadCloud } from 'lucide-react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, uploadImage } from './api'
import { useAuth } from './auth'
import { Avatar, BrowseLink, Busy, categories, Empty, formatDate, formatPrice, formatTime, ImageCover, LoadError, Notice, useResource } from './ui'

const statusLabels = { confirmed: 'Confirmed', pending: 'Awaiting payment', expired: 'Expired' }

function Status({ status }) {
  return <span className={'status status-' + status}>{statusLabels[status] || status}</span>
}

function Profile() {
  const { user, setUser } = useAuth()
  const [name, setName] = useState(user.display_name)
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState('')
  const [remove, setRemove] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(null)

  useEffect(() => {
    if (!file) { setPreview(''); return }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setNotice(null)
    try {
      const body = { display_name: name.trim() }
      if (file) body.avatar = await uploadImage(file, 'avatar')
      else if (remove) body.avatar = ''
      const profile = await api('/profile/', { method: 'PATCH', body, auth: true })
      setUser(profile)
      setName(profile.display_name)
      setFile(null)
      setRemove(false)
      setNotice({ success: true, text: 'Profile updated.' })
    } catch (failure) {
      setNotice({ text: failure.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="surface form profile-form" onSubmit={save}>
      <h2>Edit profile</h2>
      {user.github_id && <p className="profile-account muted"><Github size={16} /> Signed in with GitHub · Account ID {user.github_id}</p>}
      {notice && <Notice success={notice.success}>{notice.text}</Notice>}
      <fieldset disabled={busy}>
        <div className="avatar-editor">
          <Avatar large user={{ ...user, avatar: preview || (remove ? '' : user.avatar) }} />
          <div>
            <label className="button file-button"><Camera size={16} /> Choose avatar
              <input type="file" aria-label="Choose avatar" accept="image/jpeg,image/png,image/webp" onChange={(event) => {
                setFile(event.target.files[0] || null)
                setRemove(false)
              }} />
            </label>
            {(user.avatar || file) && !remove && <button className="text-button" type="button" onClick={() => { setFile(null); setRemove(true) }}>Remove</button>}
            <p className="muted">JPEG, PNG or WebP. Up to 5 MB.</p>
          </div>
        </div>
        <label>Display name<input required minLength={2} maxLength={80} value={name} onChange={(event) => setName(event.target.value)} /></label>
        <button className="button button-primary" type="submit">{busy ? 'Saving…' : 'Save profile'}</button>
      </fieldset>
    </form>
  )
}

function AttendeeDashboard({ tab, paymentResult, returnedBooking }) {
  const [period, setPeriod] = useState('active')
  const [working, setWorking] = useState(null)
  const [error, setError] = useState('')
  const [payment, setPayment] = useState(null)
  const resource = useResource((signal) => api('/bookings/', { auth: true, signal }), [])
  const list = resource.value?.filter((booking) => booking.period === period) || []
  const reload = resource.reload

  useEffect(() => {
    if (paymentResult !== 'returned' || !/^\d+$/.test(returnedBooking || '')) return
    const controller = new AbortController()
    api('/bookings/' + returnedBooking + '/payment-status/', {
      auth: true, method: 'POST', signal: controller.signal,
    }).then((booking) => {
      if (controller.signal.aborted) return
      setPayment(booking.status)
      reload()
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(failure.message)
    })
    return () => controller.abort()
  }, [paymentResult, returnedBooking])

  async function checkPayment(id) {
    setWorking(id)
    setError('')
    try {
      const booking = await api('/bookings/' + id + '/payment-status/', { auth: true, method: 'POST' })
      setPayment(booking.status)
      resource.reload()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setWorking(null)
    }
  }

  if (tab === 'profile') return <Profile />
  return (
    <section aria-labelledby="my-bookings">
      <div className="section-bar">
        <h2 id="my-bookings">My bookings</h2>
        <div className="pills" aria-label="Booking period">
          {[['active', 'Active'], ['past', 'Past']].map(([key, title]) =>
            <button type="button" key={key} className="pill" aria-pressed={period === key} onClick={() => setPeriod(key)}>{title}</button>)}
        </div>
      </div>
      {(payment || (paymentResult === 'returned' && returnedBooking)) && !error && (
        payment === 'confirmed' ? <Notice success>Razorpay confirmed your payment. Your spot is booked.</Notice>
          : payment === 'expired' ? <Notice>Your Razorpay checkout has closed. You can reserve another spot from the session page.</Notice>
            : <p className="muted">{payment === 'pending' ? 'Razorpay has not confirmed payment yet.' : 'Checking your payment with Razorpay…'}</p>
      )}
      {error && <Notice>{error}</Notice>}
      {resource.error && <LoadError resource={resource} />}
      {resource.pending && !resource.value && <Busy label="Loading bookings…" />}
      {resource.value && !resource.error && (list.length ? (
        <div className="row-list">{list.map((booking) => (
          <article className="surface session-row" key={booking.id}>
            <ImageCover session={booking} />
            <div className="row-title"><h3>{booking.title}</h3>
              <p><CalendarDays size={15} /> {formatDate(booking.starts_at)} · {formatTime(booking.starts_at)}</p>
              <p><MapPin size={15} /> {booking.location}</p>
            </div>
            <div className="row-actions"><Status status={booking.status} />
              {booking.status === 'pending' && <>
                <button type="button" className="button button-primary" disabled={working !== null} onClick={() => checkPayment(booking.id)}>{working === booking.id ? 'Checking…' : 'Check payment status'}</button>
                {period === 'active' && <Link className="button" to={'/sessions/' + booking.session_id}>Resume checkout <ArrowRight size={16} /></Link>}
              </>}
            </div>
          </article>
        ))}</div>
      ) : <Empty title={period === 'active' ? 'No active bookings' : 'No past bookings'} action={<BrowseLink />}>
        {period === 'active' ? 'Sessions you reserve will appear here.' : 'Completed and expired reservations will appear here.'}
      </Empty>)}
    </section>
  )
}

function CreatorBookings() {
  const [session, setSession] = useState('')
  const items = useResource((signal) => api('/creator/sessions/', { signal, auth: true }), [])
  const bookings = useResource((signal) => api('/creator/bookings/' + (session ? '?session=' + session : ''), { signal, auth: true }), [session])
  return (
    <section>
      <div className="section-bar">
        <h2>Booking overview</h2>
        <select value={session} aria-label="Filter by hosted session" onChange={(event) => setSession(event.target.value)}>
          <option value="">All sessions</option>
          {items.value?.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </div>
      {items.error && <LoadError resource={items} />}
      {bookings.error && <LoadError resource={bookings} />}
      {bookings.pending && <Busy label="Loading reservations…" />}
      {!bookings.pending && bookings.value && !bookings.error && (bookings.value.length ? (
        <div className="surface table-wrap"><table>
          <thead><tr><th scope="col">Attendee</th><th scope="col">Session</th><th scope="col">Amount</th><th scope="col">Status</th></tr></thead>
          <tbody>{bookings.value.map((booking) => (
            <tr key={booking.id}><td>{booking.attendee}</td><td>{booking.title}<small>{formatDate(booking.starts_at)}</small></td>
              <td>{formatPrice(booking.amount)}</td><td><Status status={booking.status} /></td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty title="No reservations yet">Bookings for the selected sessions will appear here.</Empty>)}
    </section>
  )
}

function CreatorSessions() {
  const [archiving, setArchiving] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const resource = useResource((signal) => api('/creator/sessions/', { signal, auth: true }), [])

  async function archive() {
    setBusy(true)
    setError('')
    try {
      await api('/creator/sessions/' + archiving + '/', { method: 'DELETE', auth: true })
      setArchiving(null)
      resource.reload()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section>
      <div className="section-bar"><h2>My sessions</h2><Link className="button button-primary" to="/creator/sessions/new"><Plus size={17} /> New session</Link></div>
      {error && <Notice>{error}</Notice>}
      {resource.error && <LoadError resource={resource} />}
      {resource.pending && !resource.value && <Busy label="Loading your sessions…" />}
      {resource.value && !resource.error && (resource.value.length ? (
        <div className="row-list">{resource.value.map((session) => (
          <article className="surface session-row" key={session.id}>
            <ImageCover session={session} />
            <div className="row-title"><h3>{session.title}</h3>
              <p><CalendarDays size={15} /> {formatDate(session.starts_at)} · {formatTime(session.starts_at)}</p>
              <p>{session.capacity - session.seats_left} of {session.capacity} spots reserved · {formatPrice(session.price)}</p>
            </div>
            <div className="row-actions">
              {session.archived ? <Status status="Archived" /> : archiving === session.id ? (
                <div className="confirm-archive">
                  <p>Remove from the public catalog? Existing bookings will stay visible.</p>
                  <div className="actions"><button className="button" type="button" disabled={busy} onClick={() => setArchiving(null)}>Keep session</button>
                    <button className="button button-danger" type="button" disabled={busy} onClick={archive}>{busy ? 'Archiving…' : 'Archive session'}</button></div>
                </div>
              ) : <div className="actions"><Link className="button" to={'/creator/sessions/' + session.id + '/edit'}>Edit</Link>
                <button className="text-button" type="button" onClick={() => { setError(''); setArchiving(session.id) }}>Archive</button></div>}
            </div>
          </article>
        ))}</div>
      ) : <Empty title="No sessions yet">Publish a session to make it available in the catalog.</Empty>)}
    </section>
  )
}

export function Dashboard() {
  const { user, config } = useAuth()
  const [params] = useSearchParams()
  const creator = user.role === 'creator'
  const tabs = creator ? [['sessions', 'My sessions'], ['bookings', 'Bookings'], ['profile', 'Profile']]
    : [['bookings', 'My bookings'], ['profile', 'Profile']]
  const selected = tabs.some(([id]) => id === params.get('tab')) ? params.get('tab') : tabs[0][0]
  const base = creator ? '/creator' : '/dashboard'
  return (
    <div className="container interior dashboard">
      <div className="dashboard-intro">
        <div><p className="kicker">{creator ? 'Creator dashboard' : 'Attendee dashboard'}</p><h1>Hello, {user.display_name.split(' ')[0]}.</h1></div>
        <Avatar user={user} large />
      </div>
      {config?.demo && !user.github_id && (
        <div className="demo-account muted">You’re using a local demo account. {config.github && <Link className="text-button" to={creator ? '/creator/sign-in' : '/attendee/sign-in'}>Use my GitHub account</Link>}</div>
      )}
      <nav className="dashboard-nav" aria-label="Dashboard sections">
        {tabs.map(([key, label]) => <Link key={key} to={base + '?tab=' + key} aria-current={key === selected ? 'page' : undefined}>{label}</Link>)}
      </nav>
      {creator ? (selected === 'profile' ? <Profile /> : selected === 'bookings' ? <CreatorBookings /> : <CreatorSessions />)
        : <AttendeeDashboard tab={selected} paymentResult={params.get('payment')} returnedBooking={params.get('booking')} />}
    </div>
  )
}

function localTime(value) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function Editor({ existing }) {
  const { config } = useAuth()
  const navigate = useNavigate()
  const [file, setFile] = useState(null)
  const [cover, setCover] = useState(existing?.cover || '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fields, setFields] = useState({})
  const reserved = existing && existing.capacity > existing.seats_left

  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setFields({})
    const form = new FormData(event.currentTarget)
    const body = Object.fromEntries(form)
    delete body.image
    if (body.starts_at) body.starts_at = new Date(body.starts_at).toISOString()
    try {
      if (file) body.cover = await uploadImage(file, 'cover')
      else if (cover !== existing?.cover) body.cover = cover
      await api('/creator/sessions/' + (existing ? existing.id + '/' : ''), {
        method: existing ? 'PATCH' : 'POST', auth: true, body,
      })
      navigate('/creator')
    } catch (failure) {
      setError(failure.message)
      setFields(failure.fields || {})
    } finally {
      setBusy(false)
    }
  }

  const issue = (name) => Array.isArray(fields[name]) && <small className="field-error">{fields[name][0]}</small>
  return (
    <form className="surface form session-form" onSubmit={save}>
      {error && <Notice>{error}</Notice>}
      <fieldset disabled={busy}>
        <label>Session title<input name="title" required maxLength={120} defaultValue={existing?.title} />{issue('title')}</label>
        <label>Description<textarea rows={5} name="description" required maxLength={5000} defaultValue={existing?.description} />{issue('description')}</label>
        <div className="form-grid">
          <label>Category<select name="category" defaultValue={existing?.category || 'meditation'}>
            {categories.slice(1).map((category) => <option value={category.id} key={category.id}>{category.name}</option>)}
          </select>{issue('category')}</label>
          <label>Starts at <small className="muted">Local time</small>
            <input type="datetime-local" name="starts_at" required disabled={reserved} defaultValue={localTime(existing?.starts_at)} />{issue('starts_at')}</label>
          <label>Duration (minutes)<input type="number" name="duration_minutes" min="5" max="480" required disabled={reserved} defaultValue={existing?.duration_minutes || 45} />{issue('duration_minutes')}</label>
          <label>Capacity<input type="number" name="capacity" min={Math.max(1, (existing?.capacity || 0) - (existing?.seats_left || 0))} max="1000" required defaultValue={existing?.capacity || 12} />{issue('capacity')}</label>
          <label>Location<input name="location" required maxLength={160} disabled={reserved} defaultValue={existing?.location} placeholder="Live online or venue name" />{issue('location')}</label>
          <label>Price (INR)<input type="number" name="price" min="0" max="99999.99" step="0.01" required disabled={reserved || !config?.payments} defaultValue={existing?.price || '0.00'} />
            {!config?.payments && <small className="muted">Razorpay Test Mode is required for paid sessions.</small>}{issue('price')}</label>
        </div>
        {reserved && <p className="muted">Schedule, location and price are locked once a spot is reserved.</p>}
        <div className="cover-editor">
          {cover && !file && <img src={cover} alt="Current session cover" />}
          <label className="button file-button"><UploadCloud size={17} /> {file ? file.name : 'Choose cover image'}
            <input type="file" name="image" aria-label="Choose cover image" accept="image/jpeg,image/png,image/webp" onChange={(event) => setFile(event.target.files[0] || null)} />
          </label>
          {(cover || file) && <button type="button" className="text-button" onClick={() => { setFile(null); setCover('') }}>Remove cover</button>}
          {issue('cover')}
        </div>
        <div className="actions"><button className="button button-primary" type="submit">{busy ? 'Saving…' : existing ? 'Save changes' : 'Publish session'} <ArrowRight size={17} /></button>
          <Link className="button" to="/creator">Cancel</Link></div>
      </fieldset>
    </form>
  )
}

export function SessionEditor() {
  const { user } = useAuth()
  const { id } = useParams()
  const resource = useResource((signal) => id ? api('/creator/sessions/' + id + '/', { auth: true, signal }) : Promise.resolve(null), [id])
  if (user.role !== 'creator') return <Navigate to="/dashboard" replace />
  return (
    <div className="container interior dashboard">
      <Link className="back-link" to="/creator"><ArrowLeft size={16} /> My sessions</Link>
      <h1>{id ? 'Edit session' : 'New session'}</h1>
      {resource.error && <LoadError resource={resource} />}
      {id && resource.pending && <Busy />}
      {(!id || (!resource.pending && resource.value && !resource.error)) && <Editor existing={resource.value} key={id || 'new'} />}
    </div>
  )
}
