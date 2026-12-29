import { useEffect, useState } from 'react'
import { ArrowRight, AudioLines, CircleAlert, Flower2, Leaf, LoaderCircle, Sparkles, Wind } from 'lucide-react'
import { Link } from 'react-router-dom'

export const categories = [
  { id: '', name: 'All sessions', icon: Sparkles },
  { id: 'meditation', name: 'Meditation', icon: Leaf },
  { id: 'breathwork', name: 'Breathwork', icon: Wind },
  { id: 'movement', name: 'Movement', icon: Flower2 },
  { id: 'sound', name: 'Sound', icon: AudioLines },
]

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 2, minimumFractionDigits: 0 })
const dateShort = new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
const clock = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit', timeZoneName: 'short' })
export const formatPrice = (price) => Number(price) ? money.format(Number(price)) : 'Free'
export const formatDate = (date) => dateShort.format(new Date(date))
export const formatTime = (date) => clock.format(new Date(date))

export function Mark() {
  return <span className="mark" aria-hidden="true"><Flower2 size={22} strokeWidth={1.7} /></span>
}

export function ImageCover({ session, loading = 'lazy' }) {
  const fallback = '/images/' + (session.category || 'meditation') + '.webp'
  return (
    <img className="cover" src={session.cover || fallback} alt="" loading={loading}
      onError={(event) => {
        if (!event.currentTarget.src.endsWith(fallback)) event.currentTarget.src = fallback
      }} />
  )
}

export function Avatar({ user, large = false }) {
  const [failed, setFailed] = useState(false)
  useEffect(() => { setFailed(false) }, [user.avatar])
  const initials = user.display_name.split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toUpperCase()
  return (
    <span className={'avatar' + (large ? ' avatar-large' : '')} aria-hidden="true">
      {user.avatar && !failed ? <img src={user.avatar} alt="" onError={() => setFailed(true)} /> : initials}
    </span>
  )
}

export function Notice({ children, success = false }) {
  return <div className={'notice' + (success ? ' success' : '')} role={success ? 'status' : 'alert'}>
    <CircleAlert size={17} aria-hidden="true" />
    <div>{children}</div>
  </div>
}

export function Busy({ label = 'Loading…' }) {
  return <div className="panel-state" role="status"><LoaderCircle className="spin" size={20} /> {label}</div>
}

export function Empty({ title, children, action }) {
  return <div className="panel-state empty"><Leaf size={26} /><h3>{title}</h3><p>{children}</p>{action}</div>
}

export function BrowseLink() {
  return <Link className="button button-primary" to="/">Explore sessions <ArrowRight size={16} /></Link>
}

export function useResource(load, dependencies) {
  const [value, setValue] = useState(null)
  const [error, setError] = useState('')
  const [pending, setPending] = useState(true)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    setPending(true)
    load(controller.signal).then((data) => {
      if (!controller.signal.aborted) setValue(data)
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(failure.message)
    }).finally(() => {
      if (!controller.signal.aborted) setPending(false)
    })
    return () => controller.abort()
  }, [...dependencies, revision])
  return { value, error, pending, reload: () => setRevision((current) => current + 1) }
}

export function LoadError({ resource }) {
  return <Notice>{resource.error} <button type="button" className="text-button" onClick={resource.reload}>Try again</button></Notice>
}
