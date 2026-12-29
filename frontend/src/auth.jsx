import { createContext, useContext, useEffect, useState } from 'react'
import { api, clearAccess, cookieAction, getConfig, restoreAccess } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [config, setConfig] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  async function initialize() {
    setLoading(true)
    setError('')
    try {
      const settings = await getConfig()
      setConfig(settings)
      if (!settings.session) return
      await restoreAccess()
      setUser(await api('/profile/', { auth: true }))
    } catch (failure) {
      if (failure.status !== 401) setError(failure.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { initialize() }, [])

  async function logInDemo(role) {
    await cookieAction('/auth/demo/' + role + '/')
    clearAccess()
    await restoreAccess()
    const profile = await api('/profile/', { auth: true })
    setUser(profile)
    return profile
  }

  async function signOut() {
    await cookieAction('/auth/logout/')
    clearAccess()
    window.location.replace('/')
  }

  return (
    <AuthContext.Provider value={{ user, setUser, config, loading, error, initialize, logInDemo, signOut }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  return useContext(AuthContext)
}
