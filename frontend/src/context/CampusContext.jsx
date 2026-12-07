import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { campusAPI } from '../services/api'
import { storage } from '../services/storage'
import { getActiveCampusId, setActiveCampusId } from '../services/activeCampus'
import { useAuth } from './AuthContext'

const CampusContext = createContext(null)

export function useCampus() {
  const ctx = useContext(CampusContext)
  if (!ctx) throw new Error('useCampus must be used inside CampusProvider')
  return ctx
}

export function CampusProvider({ children }) {
  const { isAuthenticated } = useAuth()
  const [campuses, setCampuses] = useState([])
  const [campusId, setCampusId] = useState(() => storage.getSync('campusId') || getActiveCampusId())
  const [loading, setLoading] = useState(false)
  const idRef = useRef(campusId)

  const apply = useCallback((id) => {
    idRef.current = id || null
    setCampusId(idRef.current)
    setActiveCampusId(idRef.current)
    if (idRef.current) storage.set('campusId', String(idRef.current))
    else storage.remove('campusId')
  }, [])

  useEffect(() => {
    if (!isAuthenticated) {
      setCampuses([])
      return
    }
    let cancelled = false
    setLoading(true)
    campusAPI.list()
      .then((result) => {
        if (cancelled) return
        const rows = Array.isArray(result) ? result : result?.results || []
        setCampuses(rows)
        const saved = storage.getSync('campusId') || idRef.current
        const valid = rows.some((c) => String(c.id) === String(saved))
        apply(valid ? saved : rows.length === 1 ? rows[0].id : null)
      })
      .catch(() => { if (!cancelled) setCampuses([]) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [isAuthenticated, apply])

  const campus = campuses.find((c) => String(c.id) === String(campusId)) || null
  const value = { campuses, campusId, campus, setCampusId: apply, loading }
  return <CampusContext.Provider value={value}>{children}</CampusContext.Provider>
}
