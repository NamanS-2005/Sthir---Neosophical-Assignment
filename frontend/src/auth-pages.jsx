import { useState } from 'react'
import { ArrowLeft, ArrowRight, CalendarDays, Github, PanelsTopLeft } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from './auth'
import { Busy, Mark, Notice } from './ui'

const portals = {
  attendee: { label: 'attendee', role: 'user', dashboard: '/dashboard', description: 'Browse sessions and manage your bookings.', icon: CalendarDays },
  creator: { label: 'creator', role: 'creator', dashboard: '/creator', description: 'Publish sessions and keep track of bookings.', icon: PanelsTopLeft },
}

const errors = {
  github_unavailable: 'GitHub is unavailable in this environment.',
  github_config: 'Check the GitHub OAuth client credentials and callback URL in the deployment settings.',
  github_state: 'Your GitHub session was cancelled or expired. Please try again.',
  github_failed: 'GitHub authentication could not be completed. Please try again.',
  github_flow: 'Choose a role and try again.',
  account_missing: 'This GitHub account has not registered with Sthir. Create an account to continue.',
  account_exists: 'This GitHub account already has a Sthir account. Use sign-in to continue.',
  account_role_creator: 'This GitHub account is registered as a creator.',
  account_role_attendee: 'This GitHub account is registered as an attendee.',
  creator_not_allowed: 'This deployment limits creator registration to approved GitHub accounts.',
}

function sessionQuery(params) {
  const next = params.get('next') || ''
  return /^\/sessions\/\d+$/.test(next) ? '?' + new URLSearchParams({ next }) : ''
}

function AuthLayout({ children }) {
  return <div className="container auth-page">
    <div className="auth-layout surface">
      <div className="auth-image" aria-hidden="true" />
      <div className="auth-content">
        <Link to="/" className="back-link"><ArrowLeft size={16} /> Back to explore</Link>
        <Mark />
        {children}
      </div>
    </div>
  </div>
}

export function AuthChoose({ action }) {
  const [params] = useSearchParams()
  const query = sessionQuery(params)
  const registering = action === 'sign-up'
  return <AuthLayout>
    <h1>{registering ? 'Create a Sthir account' : 'Sign in to Sthir'}</h1>
    <p className="subtitle">Choose your role to continue.</p>
    {errors[params.get('error')] && <Notice>{errors[params.get('error')]}</Notice>}
    <div className="account-actions">
      {Object.entries(portals).map(([slug, { label, description, icon: Icon }]) => (
        <Link key={slug} className="button portal-choice" to={'/' + slug + '/' + action + (slug === 'attendee' ? query : '')}>
          <Icon size={20} />
          <span><strong>{registering ? 'Sign up' : 'Sign in'} as {slug === 'attendee' ? 'an' : 'a'} {label}</strong><small>{description}</small></span>
          <ArrowRight size={17} />
        </Link>
      ))}
    </div>
    <p className="auth-alternate">{registering ? 'Already have an account?' : 'New to Sthir?'} <Link className="text-button" to={(registering ? '/sign-in' : '/sign-up') + query}>{registering ? 'Sign in' : 'Create an account'}</Link></p>
  </AuthLayout>
}

export function AuthPortal({ portal, action }) {
  const { user, config, loading, error: authError, initialize, logInDemo } = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const { label, role, dashboard, description } = portals[portal]
  const registering = action === 'sign-up'
  const query = portal === 'attendee' ? sessionQuery(params) : ''
  const next = new URLSearchParams(query).get('next') || dashboard
  const githubHref = '/api/auth/github/?' + new URLSearchParams({ portal, action, next, ...(user?.github_id ? { switch_account: '1' } : {}) })
  const errorKey = params.get('error')
  const accountPortal = { account_role_attendee: 'attendee', account_role_creator: 'creator' }[errorKey]

  async function demo() {
    setWorking(true)
    setError('')
    try {
      await logInDemo(role)
      navigate(next, { replace: true })
    } catch (failure) {
      setError(failure.message)
    } finally {
      setWorking(false)
    }
  }

  return <AuthLayout>
    <div className="auth-role-line">
      <Link className="text-button" to={'/' + action + query}>Change role</Link>
    </div>
    <h1>{label[0].toUpperCase() + label.slice(1)} {registering ? 'sign-up' : 'sign-in'}</h1>
    <p className="subtitle">{description}</p>
    {error && <Notice>{error}</Notice>}
    {!error && errors[errorKey] && <Notice>
      {errors[errorKey]} {accountPortal && <Link className="text-button" to={'/' + accountPortal + '/sign-in' + (accountPortal === 'attendee' ? query : '')}>Go to {accountPortal} sign-in</Link>}
    </Notice>}
    {authError && <Notice>{authError} <button className="text-button" type="button" onClick={initialize}>Try again</button></Notice>}
    {loading ? <Busy label="Checking sign-in…" /> : <div className="account-actions">
      {config?.github ? <a className="button button-primary full-width" href={githubHref}>
        <Github size={18} /> {registering ? 'Sign up with GitHub' : 'Continue with GitHub'} <ArrowRight size={17} />
      </a> : config && <div className="provider-unavailable">
        <button type="button" className="button button-primary full-width" disabled><Github size={18} /> {registering ? 'Sign up with GitHub' : 'Continue with GitHub'}</button>
        <p className="muted">{config.demo ? 'Add the GitHub OAuth client ID and secret to .env to enable GitHub.' : 'GitHub is currently unavailable.'}</p>
      </div>}
      {!registering && user?.role === role && <Link className="button full-width" to={next}>Open my dashboard <ArrowRight size={17} /></Link>}
    </div>}
    <p className="auth-alternate">{registering ? 'Already have an account?' : 'New to Sthir?'} <Link className="text-button" to={'/' + portal + '/' + (registering ? 'sign-in' : 'sign-up') + query}>
      {registering ? 'Sign in' : 'Create an account'}
    </Link></p>
    {!registering && config?.demo && <div className="demo-options">
      <h2>Try the local demo</h2>
      <button className="button" type="button" disabled={working} onClick={demo}>{working ? 'Signing in…' : 'Demo ' + label}</button>
    </div>}
  </AuthLayout>
}
