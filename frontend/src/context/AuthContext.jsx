import { createContext, useContext, useState, useEffect } from 'react'
import { authAPI } from '../services/api'

const AuthContext = createContext(null)

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    checkAuth()
  }, [])

  const checkAuth = async () => {
    const token = localStorage.getItem('authToken')
    const storedUser = localStorage.getItem('user')

      if (token) {
        try {
          const userData = await authAPI.getProfile()
          const user = {
            id: userData.id,
            username: userData.username,
            email: userData.email,
            firstName: userData.first_name,
            lastName: userData.last_name,
            isStaff: userData.is_staff,
            isSuperuser: userData.is_superuser,
            isAdmin: !!userData.is_superuser,
            role: userData.is_superuser ? 'admin' : (userData.is_staff ? 'staff' : 'user'),
          }
          setUser(user)
          setIsAuthenticated(true)
          localStorage.setItem('user', JSON.stringify(user))
        } catch (error) {
          console.error('Auth check failed:', error)
          localStorage.removeItem('authToken')
          localStorage.removeItem('user')
          setIsAuthenticated(false)
          setUser(null)
        }
      } else if (storedUser) {
        try {
          setUser(JSON.parse(storedUser))
          setIsAuthenticated(true)
        } catch {
          localStorage.removeItem('user')
          setIsAuthenticated(false)
          setUser(null)
        }
      }

    setLoading(false)
  }

  const login = async (userData) => {
    try {
      const enriched = {
        ...userData,
        isSuperuser: !!userData.isSuperuser,
        isAdmin: !!userData.isSuperuser,
        role: userData.isSuperuser ? 'admin' : (userData.isStaff ? 'staff' : 'user'),
      }
      localStorage.setItem('user', JSON.stringify(enriched))
      setUser(enriched)
      setIsAuthenticated(true)
      return { success: true }
    } catch (error) {
      console.error('Login failed:', error)
      return {
        success: false,
        error: error.response?.data?.error || error.message || 'Login failed'
      }
    }
  }

  const logout = async () => {
    const token = localStorage.getItem('authToken')

    try {
      if (token) {
        await authAPI.logout()
      }
    } catch (error) {
      console.error('Logout API call failed:', error)
    }

    localStorage.clear()
    setUser(null)
    setIsAuthenticated(false)
    const isFile = window.location.protocol === 'file:'
    window.location.href = isFile
      ? window.location.pathname + '#/login'
      : '/login'
  }

  const updateProfile = async (profileData) => {
    try {
      const data = await authAPI.updateProfile(profileData)
      const updatedUser = {
        ...user,
        firstName: data.first_name || user.firstName,
        lastName: data.last_name || user.lastName,
        email: data.email || user.email,
      }
      setUser(updatedUser)
      localStorage.setItem('user', JSON.stringify(updatedUser))
      return { success: true }
    } catch (error) {
      return { success: false, error: error.message }
    }
  }

  return (
    <AuthContext.Provider value={{
      user,
      isAuthenticated,
      login,
      logout,
      updateProfile,
      loading
    }}>
      {children}
    </AuthContext.Provider>
  )
}