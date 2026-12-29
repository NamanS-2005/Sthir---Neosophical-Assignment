import { createRoot } from 'react-dom/client'
import { useEffect, useState } from 'react'
import { ArrowRight, LogOut } from 'lucide-react'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/fraunces'
import { AuthProvider, useAuth } from './auth'
import { AuthChoose, AuthPortal } from './auth-pages'
import { Catalog, SessionDetail } from './catalog'
import { Dashboard, SessionEditor } from './dashboard'
import { Avatar, BrowseLink, Busy, Empty, Mark, Notice } from './ui'
import './styles.css'

function Brand() {
  return <Link to="/" className="brand" aria-label="Sthir home"><Mark /> Sthir<span>.</span></Link>
}

function Header() {
  const { user, signOut } = useAuth()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const dashboard = user?.role === 'creator' ? '/creator' : '/dashboard'

  async function leave() {
    setBusy(true)
    setError('')
    try {
      await signOut()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <header className="site-header">
      <div className="container header-inner">
        <Brand />
        <nav aria-label="Main navigation">
          <NavLink to="/" end>Explore</NavLink>
          {user && <NavLink to={dashboard}>{user.role === 'creator' ? 'Creator dashboard' : 'My bookings'}</NavLink>}
        </nav>
        <div className="header-actions">
          {user ? <>
            <Link to={dashboard + '?tab=profile'} aria-label="Edit profile"><Avatar user={user} /></Link>
            <button type="button" className="icon-button sign-out" aria-label="Sign out" title="Sign out" disabled={busy} onClick={leave}><LogOut size={18} /></button>
          </> : <>
            <Link to="/sign-up" className="header-sign-up">Sign up</Link>
            <Link to="/sign-in" className="button button-primary sign-in">Sign in <ArrowRight size={16} /></Link>
          </>}
        </div>
      </div>
      {error && <div className="container"><Notice>{error}</Notice></div>}
    </header>
  )
}

function Protected({ creator = false, children }) {
  const { user, loading, error, initialize } = useAuth()
  if (loading) return <div className="container interior"><Busy label="Checking sign-in…" /></div>
  if (error) return <div className="container interior"><Notice>{error} <button type="button" className="text-button" onClick={initialize}>Try again</button></Notice></div>
  if (!user) return <Navigate to={creator ? "/creator/sign-in" : "/attendee/sign-in"} replace />
  if (creator && user.role !== 'creator') return <Navigate to="/dashboard" replace />
  if (!creator && user.role === 'creator') return <Navigate to="/creator" replace />
  return children
}

function DetailRoute() {
  const { id } = useParams()
  return <SessionDetail key={id} />
}

function App() {
  const { pathname, hash } = useLocation()
  useEffect(() => { if (!hash) window.scrollTo(0, 0) }, [pathname, hash])
  return <>
    <a className="skip-link" href="#main">Skip to content</a>
    <Header />
    <main id="main" tabIndex={-1}>
      <Routes>
        <Route path="/" element={<Catalog />} />
        <Route path="/sessions/:id" element={<DetailRoute />} />
        <Route path="/sign-in" element={<AuthChoose action="sign-in" />} />
        <Route path="/sign-up" element={<AuthChoose action="sign-up" />} />
        <Route path="/attendee/sign-in" element={<AuthPortal key="attendee-sign-in" portal="attendee" action="sign-in" />} />
        <Route path="/attendee/sign-up" element={<AuthPortal key="attendee-sign-up" portal="attendee" action="sign-up" />} />
        <Route path="/creator/sign-in" element={<AuthPortal key="creator-sign-in" portal="creator" action="sign-in" />} />
        <Route path="/creator/sign-up" element={<AuthPortal key="creator-sign-up" portal="creator" action="sign-up" />} />
        <Route path="/dashboard" element={<Protected><Dashboard /></Protected>} />
        <Route path="/creator" element={<Protected creator><Dashboard /></Protected>} />
        <Route path="/creator/sessions/new" element={<Protected creator><SessionEditor /></Protected>} />
        <Route path="/creator/sessions/:id/edit" element={<Protected creator><SessionEditor /></Protected>} />
        <Route path="*" element={<div className="container interior"><Empty title="Page not found" action={<BrowseLink />}>The page you’re looking for is unavailable.</Empty></div>} />
      </Routes>
    </main>
    <footer className="site-footer"><div className="container footer-inner"><Brand /><Link to="/">Explore sessions <ArrowRight size={15} /></Link></div></footer>
  </>
}

createRoot(document.getElementById('root')).render(<BrowserRouter><AuthProvider><App /></AuthProvider></BrowserRouter>)
