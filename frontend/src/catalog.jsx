import { useEffect, useRef, useState } from 'react'
import { ArrowDownRight, ArrowLeft, ArrowRight, CalendarDays, ChevronLeft, ChevronRight, Clock3, MapPin, Search, Users, X } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from './api'
import { useAuth } from './auth'
import { Busy, categories, Empty, formatDate, formatPrice, formatTime, ImageCover, LoadError, Notice, useResource } from './ui'

function SessionCard({ session, index }) {
  return (
    <article className="session-card">
      <Link className="card-link" to={'/sessions/' + session.id} aria-label={'View ' + session.title}>
        <div className="card-image">
          <ImageCover session={session} loading={index < 4 ? 'eager' : 'lazy'} />
          <span className="chip">{session.category_label}</span>
        </div>
        <div className="card-body">
          <div className="card-meta"><CalendarDays size={14} /> {formatDate(session.starts_at)} <span>·</span> {session.duration_minutes} min</div>
          <h3>{session.title}</h3>
          <p>with {session.creator_name}</p>
          <div className="card-end">
            <span className="location"><MapPin size={15} /> {session.location}</span>
            <strong>{formatPrice(session.price)}</strong>
          </div>
        </div>
      </Link>
    </article>
  )
}

export function Catalog() {
  const [params, setParams] = useSearchParams()
  const category = params.get('category') || ''
  const query = params.get('q') || ''
  const page = Number(params.get('page')) || 1
  const [search, setSearch] = useState(query)
  const catalogRef = useRef(null)
  const resource = useResource((signal) => api('/sessions/?' + new URLSearchParams({
    category, q: query, page: String(page),
  }), { signal }), [category, query, page])

  useEffect(() => { setSearch(query) }, [query])
  useEffect(() => {
    if (search === query) return
    const timer = setTimeout(() => {
      const updated = new URLSearchParams(params)
      if (search.trim()) updated.set('q', search.trim())
      else updated.delete('q')
      updated.delete('page')
      setParams(updated, { replace: true, preventScrollReset: true })
    }, 250)
    return () => clearTimeout(timer)
  }, [search, query, params, setParams])

  function filter(key, value) {
    const updated = new URLSearchParams(params)
    if (key !== 'page') updated.delete('page')
    if (value) updated.set(key, value)
    else updated.delete(key)
    setParams(updated, { preventScrollReset: true })
    if (key === 'page') catalogRef.current?.scrollIntoView()
  }

  return (
    <div className="container home">
      <section className="hero" aria-labelledby="hero-heading">
        <div className="hero-content">
          <div className="hero-tag"><span /> LIVE INSTRUCTOR-LED SESSIONS</div>
          <h1 id="hero-heading">Find your<br />still point<span>.</span></h1>
          <p>Make time for yourself with guided meditation, breathwork, movement and sound.</p>
          <a className="button button-light" href="#sessions">Explore sessions <ArrowDownRight size={17} /></a>
        </div>
      </section>

      <section className="catalog" id="sessions" aria-labelledby="catalog-heading" ref={catalogRef}>
        <div className="catalog-heading">
          <div><h2 id="catalog-heading">Find a session</h2><p>Explore upcoming sessions and reserve a spot.</p></div>
          <form className="search" role="search" onSubmit={(event) => { event.preventDefault(); filter('q', search.trim()) }}>
            <Search aria-hidden="true" size={18} />
            <input type="search" aria-label="Search sessions" placeholder="Search sessions…" value={search}
              onChange={(event) => setSearch(event.target.value)} />
            {search && <button type="button" className="icon-button" aria-label="Clear search" onClick={() => { setSearch(''); filter('q', '') }}><X size={16} /></button>}
          </form>
        </div>
        <div className="catalog-filters">
          <div className="pills" aria-label="Filter by category">
            {categories.map(({ id, name, icon: Icon }) => (
              <button className="pill" type="button" key={id} aria-pressed={category === id} onClick={() => filter('category', id)}>
                <Icon size={15} /> {name}
              </button>
            ))}
          </div>
          <span className="result-count" aria-live="polite">
            {!resource.pending && resource.value ? resource.value.count + (resource.value.count === 1 ? ' session' : ' sessions') : ''}
          </span>
        </div>
        {resource.pending && !resource.value && <Busy label="Loading sessions…" />}
        {resource.error && <LoadError resource={resource} />}
        {resource.value && !resource.error && (
          resource.value.results.length
            ? <div className="session-grid" aria-busy={resource.pending}>
                {resource.value.results.map((session, index) => <SessionCard session={session} index={index} key={session.id} />)}
              </div>
            : <Empty title="No sessions found" action={<button className="button" type="button" onClick={() => { setSearch(''); setParams({}) }}>Clear filters</button>}>Try a different search or category.</Empty>
        )}
        {resource.value && (resource.value.next || resource.value.previous) && (
          <nav className="pagination" aria-label="Catalog pages">
            <button className="button" type="button" disabled={!resource.value.previous || resource.pending} onClick={() => filter('page', page - 1)}><ChevronLeft size={16} /> Previous</button>
            <span>Page {page}</span>
            <button className="button" type="button" disabled={!resource.value.next || resource.pending} onClick={() => filter('page', page + 1)}>Next <ChevronRight size={16} /></button>
          </nav>
        )}
      </section>
    </div>
  )
}

export function SessionDetail() {
  const { id } = useParams()
  const { user, loading, config } = useAuth()
  const [booking, setBooking] = useState(null)
  const [checkoutUrl, setCheckoutUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const resource = useResource((signal) => api('/sessions/' + id + '/', { signal }), [id])
  const session = resource.value

  useEffect(() => {
    if (user?.role !== 'user') return
    const controller = new AbortController()
    api('/bookings/', { auth: true, signal: controller.signal }).then((items) => {
      if (!controller.signal.aborted) {
        setBooking(items.find((item) => String(item.session_id) === id && item.status !== 'expired') || null)
      }
    }).catch(() => {})
    return () => controller.abort()
  }, [id, user])

  async function book() {
    setBusy(true)
    setError('')
    try {
      const data = await api('/sessions/' + id + '/book/', { method: 'POST', auth: true })
      setBooking(data.booking)
      setCheckoutUrl(data.checkout_url || '')
      resource.reload()
    } catch (failure) {
      setError(failure.message)
      resource.reload()
    } finally {
      setBusy(false)
    }
  }

  const closed = session && new Date(session.starts_at) <= new Date()
  const isPaid = session && Number(session.price) > 0
  const buttonText = isPaid ? 'Prepare Razorpay checkout' : 'Book now'
  return (
    <div className="container interior">
      <Link className="back-link" to="/"><ArrowLeft size={16} /> All sessions</Link>
      {resource.pending && !session && <Busy />}
      {resource.error && <LoadError resource={resource} />}
      {session && !resource.error && <>
        <div className="detail-hero"><ImageCover session={session} loading="eager" /></div>
        <div className="detail-grid">
          <div>
            <span className="chip chip-soft">{session.category_label}</span>
            <h1>{session.title}</h1>
            <p className="subtitle">Hosted by {session.creator_name}</p>
            <hr />
            <h2>About this session</h2>
            <p className="description">{session.description}</p>
          </div>
          <aside className="surface book-box" aria-label="Booking information">
            <p className="book-price">{formatPrice(session.price)} {Number(session.price) > 0 && <small>per person</small>}</p>
            <div className="detail-meta">
              <span><CalendarDays size={19} /> <span>{formatDate(session.starts_at)} <small>{formatTime(session.starts_at)}</small></span></span>
              <span><Clock3 size={19} /> {session.duration_minutes} minutes</span>
              <span><MapPin size={19} /> {session.location}</span>
              <span><Users size={19} /> {closed ? 'Booking closed' : session.seats_left ? session.seats_left + ' spots available' : 'Sold out'}</span>
            </div>
            {error && <Notice>{error}</Notice>}
            {booking?.status === 'confirmed' ? <>
              <Notice success>Booking confirmed.</Notice>
              <Link className="button button-primary full-width" to="/dashboard">View my bookings <ArrowRight size={17} /></Link>
            </> : checkoutUrl ? <>
              <a className="button button-primary full-width" href={checkoutUrl} target="_blank" rel="noopener noreferrer">
                Open Razorpay checkout <ArrowRight size={17} />
              </a>
              <p className="payment-note"><Link className="text-button" to={'/dashboard?payment=returned&booking=' + booking.id}>Check payment status</Link></p>
            </> : !closed && (session.booking_available || booking?.status === 'pending') ? (
              user?.role === 'creator' ? <p className="muted">Sign in with an attendee account to reserve a spot.</p>
                : user ? <button className="button button-primary full-width" type="button" disabled={busy} onClick={book}>{busy ? 'Reserving…' : buttonText} <ArrowRight size={17} /></button>
                  : <Link className="button button-primary full-width" to={'/attendee/sign-in?next=' + encodeURIComponent('/sessions/' + id)} aria-disabled={loading || undefined}>Sign in to book <ArrowRight size={17} /></Link>
            ) : <button className="button full-width" type="button" disabled>{closed ? 'Booking closed' : session.seats_left ? (isPaid && config?.payments === false ? 'Razorpay checkout unavailable' : 'Booking unavailable') : 'Sold out'}</button>}
            {isPaid && booking?.status !== 'confirmed' && (
              <p className="muted payment-note">{config?.payments === false
                ? (config.demo ? 'Set your Razorpay Test Mode keys in .env to enable checkout.' : 'Test payments are currently unavailable.')
                : 'Razorpay opens in a new tab in Test Mode. Return here to check payment status.'}</p>
            )}
          </aside>
        </div>
      </>}
    </div>
  )
}
