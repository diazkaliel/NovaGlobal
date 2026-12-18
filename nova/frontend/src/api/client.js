import axios from 'axios'
import { isLocalHost } from '../utils/system'

const getBaseURL = () => {
  if (import.meta.env.VITE_API_URL) {
    return import.meta.env.VITE_API_URL
  }

  const host = window.location.hostname
  const port = window.location.port

  // Si estamos en localhost, 127.0.0.1, IP local, o usando un puerto de desarrollo (ej. :5173)
  if (isLocalHost(host) || port) {
    return `http://${host}:8000`
  }
  const parts = host.split('.')
  const rootDomain = parts.slice(-2).join('.')
  return `https://api.${rootDomain}`
}

const baseURL = getBaseURL()

const api = axios.create({
  baseURL,
  headers: { 'Content-Type': 'application/json' },
})

// Promesa compartida para que múltiples 401 simultáneos disparen un único /auth/refresh
let refreshInFlight = null

async function requestFreshAccessToken() {
  const refreshToken = localStorage.getItem('refresh_token')
  if (!refreshToken) {
    throw new Error('NO_REFRESH_TOKEN')
  }

  if (!refreshInFlight) {
    refreshInFlight = axios
      .post(
        `${baseURL}/auth/refresh`,
        { refresh_token: refreshToken },
        { headers: { 'Content-Type': 'application/json' } }
      )
      .then((res) => {
        const nextAccess = res.data?.access_token
        const nextRefresh = res.data?.refresh_token
        if (!nextAccess) {
          throw new Error('INVALID_REFRESH_RESPONSE')
        }
        localStorage.setItem('access_token', nextAccess)
        if (nextRefresh) {
          localStorage.setItem('refresh_token', nextRefresh)
        }
        return nextAccess
      })
      .finally(() => {
        refreshInFlight = null
      })
  }

  return refreshInFlight
}

function clearSessionAndRedirect() {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
  const path = window.location.pathname
  if (!path.endsWith('/login')) {
    window.location.href = path.startsWith('/bravo') ? '/bravo/login' : '/login'
  }
}

// Interceptor: agrega el token automáticamente a cada request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Interceptor: ante un 401, renueva silenciosamente la sesión con refresh_token y reintenta
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config
    const status = error.response?.status
    const url = originalRequest?.url || ''

    const isAuthBypass =
      url.includes('/auth/login') ||
      url.includes('/auth/refresh') ||
      url.includes('/auth/logout')

    if (status === 401 && originalRequest && !isAuthBypass && !originalRequest._retry) {
      originalRequest._retry = true
      try {
        const newAccessToken = await requestFreshAccessToken()
        originalRequest.headers = originalRequest.headers || {}
        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`
        return api(originalRequest)
      } catch {
        clearSessionAndRedirect()
        return Promise.reject(error)
      }
    }

    if (status === 401 && !isAuthBypass) {
      clearSessionAndRedirect()
    }

    return Promise.reject(error)
  }
)

export default api
