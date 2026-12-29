import { createRoot } from 'react-dom/client'
import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Github, LayoutDashboard, LogOut } from 'lucide-react'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/fraunces'
import { AuthProvider, useAuth } from './auth'
import { Catalog, SessionDetail } from './catalog'
import { Dashboard, SessionEditor } from './dashboard'
import { Avatar, BrowseLink, Busy, Empty, Mark, Notice } from './ui'
import './styles.css'

function Brand() {
  return <Link to="/" className="brand" aria-label="Stillpoint home"><Mark /> Stillpoint<span>.</span></Link>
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
          </> : <Link to="/sign-in" className="button button-primary sign-in">Sign in <ArrowRight size={16} /></Link>}
        </div>
      </div>
      {error && <div className="container"><Notice>{error}</Notice></div>}
    </header>
  )
}

const signInErrors = {
  github_unavailable: 'GitHub sign-in is unavailable in this environment.',
  github_state: 'The GitHub sign-in was cancelled or expired. Please try again.',
  github_failed: 'GitHub sign-in could not be completed. Please try again.',
}

function SignIn() {
  const { user, config, loading, error: authError, initialize, logInDemo } = useAuth()
  const [params] = useSearchParams()
  const [working, setWorking] = useState('')
  const [error, setError] = useState('')
  const requestedPath = params.get('next') || ''
  const next = /^\/sessions\/\d+$/.test(requestedPath) ? requestedPath : ''
  const navigate = useNavigate()

  async function demo(role) {
    setWorking(role)
    setError('')
    try {
      const profile = await logInDemo(role)
      navigate(profile.role === 'creator' ? '/creator' : (next || '/dashboard'), { replace: true })
    } catch (failure) {
      setError(failure.message)
    } finally {
      setWorking('')
    }
  }

  return (
    <div className="container auth-page">
      <div className="auth-layout surface">
        <div className="auth-image" aria-hidden="true" />
        <div className="auth-content">
          <Link to="/" className="back-link"><ArrowLeft size={16} /> Back to explore</Link>
          <Mark />
          <h1>{user ? 'You’re signed in.' : 'Welcome to Stillpoint.'}</h1>
          <p className="subtitle">{user ? 'Open your dashboard to manage your activity.' : 'Sign in to reserve a spot or manage the sessions you host.'}</p>
          {error && <Notice>{error}</Notice>}
          {!error && signInErrors[params.get('error')] && <Notice>{signInErrors[params.get('error')]}</Notice>}
          {authError && <Notice>{authError} <button className="text-button" type="button" onClick={initialize}>Try again</button></Notice>}
          {loading ? <Busy label="Checking sign-in…" /> : user ? <Link className="button button-primary full-width" to={user.role === 'creator' ? '/creator' : (next || '/dashboard')}><LayoutDashboard size={18} /> Continue <ArrowRight size={17} /></Link> : <>
            {config?.github && <a className="button button-primary full-width" href={'/api/auth/github/?next=' + encodeURIComponent(next || '/dashboard')}><Github size={18} /> Continue with GitHub <ArrowRight size={17} /></a>}
            {config?.demo && <div className="demo-options">
              <h2>Try the local demo</h2>
              <div className="demo-buttons">
                <button className="button" disabled={!!working} type="button" onClick={() => demo('user')}>{working === 'user' ? 'Signing in…' : 'Demo attendee'}</button>
                <button className="button" disabled={!!working} type="button" onClick={() => demo('creator')}>{working === 'creator' ? 'Signing in…' : 'Demo creator'}</button>
              </div>
            </div>}
            {config && !config.github && !config.demo && <Notice>Sign-in is currently unavailable.</Notice>}
          </>}
        </div>
      </div>
    </div>
  )
}

function Protected({ creator = false, children }) {
  const { user, loading, error, initialize } = useAuth()
  if (loading) return <div className="container interior"><Busy label="Checking sign-in…" /></div>
  if (error) return <div className="container interior"><Notice>{error} <button type="button" className="text-button" onClick={initialize}>Try again</button></Notice></div>
  if (!user) return <Navigate to="/sign-in" replace />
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
        <Route path="/sign-in" element={<SignIn />} />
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
