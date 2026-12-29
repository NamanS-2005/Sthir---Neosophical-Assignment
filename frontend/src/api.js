let accessToken = ''
let configPromise
let refreshPromise

async function request(path, options = {}) {
  let response
  try {
    response = await fetch('/api' + path, {
      ...options,
      headers: { Accept: 'application/json', ...options.headers },
      credentials: 'same-origin',
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Could not connect. Check your connection and try again.')
  }
  if (response.status === 204) return null
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const field = Object.entries(data).find(([, value]) => Array.isArray(value) && value.length)
    const detail = data.detail || field?.[1][0]
    const error = new Error(detail || 'Something went wrong. Please try again.')
    error.status = response.status
    error.fields = data
    throw error
  }
  return data
}

export function getConfig() {
  configPromise ??= request('/auth/config/').catch((error) => {
    configPromise = undefined
    throw error
  })
  return configPromise
}

export async function cookieAction(path) {
  const { csrf } = await getConfig()
  return request(path, { method: 'POST', headers: { 'X-CSRFToken': csrf } })
}

export async function restoreAccess() {
  if (!refreshPromise) {
    const refresh = async () => {
      const { access } = await cookieAction('/auth/refresh/')
      accessToken = access
    }
    const promise = navigator.locks ? navigator.locks.request('stillpoint-auth', refresh) : refresh()
    refreshPromise = promise.finally(() => { refreshPromise = undefined })
  }
  return refreshPromise
}

export function clearAccess() {
  accessToken = ''
}

export async function api(path, { method = 'GET', body, signal, auth = false } = {}) {
  const isForm = body instanceof FormData
  const headers = body && !isForm ? { 'Content-Type': 'application/json' } : {}
  const send = () => request(path, {
    method,
    body: body && !isForm ? JSON.stringify(body) : body,
    signal,
    headers: { ...headers, ...(auth && accessToken ? { Authorization: 'Bearer ' + accessToken } : {}) },
  })
  const tokenUsed = accessToken
  try {
    return await send()
  } catch (error) {
    if (!auth || error.status !== 401) throw error
    if (accessToken === tokenUsed) await restoreAccess()
    return send()
  }
}

export async function uploadImage(image, kind) {
  if (image.size > 5 * 1024 * 1024) throw new Error('Choose an image under 5 MB.')
  const body = new FormData()
  body.set('image', image)
  body.set('kind', kind)
  const { url } = await api('/uploads/', { method: 'POST', body, auth: true })
  return url
}
