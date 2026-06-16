import axios from 'axios'

const BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')

const storage = {
  get(key) {
    try { return localStorage.getItem(key) } catch { return null }
  },
  set(key, value) {
    try { localStorage.setItem(key, value) } catch { /* noop */ }
  },
  remove(key) {
    try { localStorage.removeItem(key) } catch { /* noop */ }
  }
}

let logoutCallback = null

export const setLogoutCallback = (callback) => {
  logoutCallback = callback
}

const apiClient = axios.create({
  baseURL: BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
})

apiClient.interceptors.request.use(
  (config) => {
    const token = storage.get('authToken')
    if (token) {
      config.headers.Authorization = `Token ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (!error.response) {
      return Promise.reject(new Error('Cannot connect to server.'))
    }

    const originalRequest = error.config

    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true

      storage.remove('authToken')
      storage.remove('user')

      if (logoutCallback) {
        logoutCallback()
      } else if (window.location.protocol === 'file:') {
        window.location.hash = '#/login'
      } else {
        window.location.href = '/login'
      }
    }

    return Promise.reject(error)
  }
)

export const authAPI = {
  login: async (username, password) => {
    const response = await apiClient.post('/api/auth/login/', { username, password })
    return response.data
  },

  getProfile: async () => {
    const response = await apiClient.get('/api/auth/profile/')
    return response.data
  },

  updateProfile: async (data) => {
    const response = await apiClient.patch('/api/auth/update_profile/', data)
    return response.data
  },

  logout: async () => {
    try {
      const response = await apiClient.post('/api/auth/logout/')
      return response.data
    } catch (error) {
      console.error('Logout failed:', error)
      throw error
    }
  },
}

export const studentsAPI = {
  getAll: async () => {
    const response = await apiClient.get('/api/students/')
    return response.data.results || response.data
  },

  getById: async (id) => {
    const response = await apiClient.get(`/api/students/${id}/`)
    return response.data
  },

  create: async (data) => {
    const response = await apiClient.post('/api/students/', data)
    return response.data
  },

  update: async (id, data) => {
    const response = await apiClient.put(`/api/students/${id}/`, data)
    return response.data
  },

  patch: async (id, data) => {
    const response = await apiClient.patch(`/api/students/${id}/`, data)
    return response.data
  },

  delete: async (id) => {
    const response = await apiClient.delete(`/api/students/${id}/`)
    return response.data
  },

  getStats: async () => {
    const response = await apiClient.get('/api/students/statistics/')
    return response.data
  },
}

export const academicAPI = {
  getSections: async () => {
    const response = await apiClient.get('/api/sections/')
    return response.data.results || response.data
  },

  createSection: async (data) => {
    const response = await apiClient.post('/api/sections/', data)
    return response.data
  },

  updateSection: async (id, data) => {
    const response = await apiClient.put(`/api/sections/${id}/`, data)
    return response.data
  },

  deleteSection: async (id) => {
    const response = await apiClient.delete(`/api/sections/${id}/`)
    return response.data
  },

  getTracks: async () => {
    const response = await apiClient.get('/api/tracks/')
    return response.data.results || response.data
  },

  createTrack: async (data) => {
    const response = await apiClient.post('/api/tracks/', data)
    return response.data
  },

  getStrands: async () => {
    const response = await apiClient.get('/api/strands/')
    return response.data.results || response.data
  },

  createStrand: async (data) => {
    const response = await apiClient.post('/api/strands/', data)
    return response.data
  },

  getCourses: async () => {
    const response = await apiClient.get('/api/courses/')
    return response.data.results || response.data
  },

  createCourse: async (data) => {
    const response = await apiClient.post('/api/courses/', data)
    return response.data
  },

  getAssessmentTypes: async () => {
    const response = await apiClient.get('/api/assessment-types/')
    return response.data.results || response.data
  },

  getAssessments: async () => {
    const response = await apiClient.get('/api/assessments/')
    return response.data.results || response.data
  },

  getAssessment: async (id) => {
    const response = await apiClient.get(`/api/assessments/${id}/`)
    return response.data
  },

  createTemplateAssessment: async (data) => {
    const response = await apiClient.post('/api/assessments/', data)
    return response.data
  },

  updateAssessmentTemplate: async (id, data) => {
    const response = await apiClient.patch(`/api/assessments/${id}/`, data)
    return response.data
  },

  deleteAssessment: async (id) => {
    const response = await apiClient.delete(`/api/assessments/${id}/`)
    return response.data
  },

  getAssessmentScores: async (assessmentId) => {
    const response = await apiClient.get(`/api/assessments/${assessmentId}/scores/`)
    return response.data.results || response.data
  },

  addAssessmentScore: async (data) => {
    const response = await apiClient.post('/api/student-assessments/', data)
    return response.data
  },

  getStudentAssessments: async () => {
    const response = await apiClient.get('/api/student-assessments/')
    return response.data.results || response.data
  },

  createAssessment: async (data) => {
    const response = await apiClient.post('/api/student-assessments/', data)
    return response.data
  },

  updateAssessment: async (id, data) => {
    const response = await apiClient.patch(`/api/student-assessments/${id}/`, data)
    return response.data
  },
}

export const financeAPI = {
  getPayments: async () => {
    const response = await apiClient.get('/api/payments/')
    return response.data.results || response.data
  },

  createPayment: async (data) => {
    const response = await apiClient.post('/api/payments/', data)
    return response.data
  },

  getPaymentById: async (id) => {
    const response = await apiClient.get(`/api/payments/${id}/`)
    return response.data
  },

  confirmPayment: async (id) => {
    const response = await apiClient.patch(`/api/payments/${id}/`, { status: 'confirmed' })
    return response.data
  },

  getTuition: async () => {
    const response = await apiClient.get('/api/tuition-payments/')
    return response.data.results || response.data
  },

  getTuitionByStudent: async (studentId) => {
    const response = await apiClient.get(`/api/tuition-payments/?student_id=${studentId}`)
    return response.data.results || response.data
  },

  createTuition: async (data) => {
    const response = await apiClient.post('/api/tuition-payments/', data)
    return response.data
  },

  updateTuition: async (id, data) => {
    const response = await apiClient.put(`/api/tuition-payments/${id}/`, data)
    return response.data
  },

  deleteTuition: async (id) => {
    const response = await apiClient.delete(`/api/tuition-payments/${id}/`)
    return response.data
  },

  getRevenue: async () => {
    const response = await apiClient.get('/api/revenue/')
    return response.data
  },

  getRevenueByRange: async (start, end) => {
    const response = await apiClient.get(`/api/revenue/?start=${start}&end=${end}`)
    return response.data
  },

  getSales: async () => {
    const response = await apiClient.get('/api/sales/')
    return response.data.results || response.data
  },

  createSale: async (data) => {
    const response = await apiClient.post('/api/sales/', data)
    return response.data
  },

  getProducts: async () => {
    const response = await apiClient.get('/api/products/')
    return response.data.results || response.data
  },

  createProduct: async (data) => {
    const response = await apiClient.post('/api/products/', data)
    return response.data
  },

  updateProduct: async (id, data) => {
    const response = await apiClient.patch(`/api/products/${id}/`, data)
    return response.data
  },

  deleteProduct: async (id) => {
    const response = await apiClient.delete(`/api/products/${id}/`)
    return response.data
  },

  getPending: async () => {
    const response = await apiClient.get('/api/payments/?status=pending')
    return response.data.results || response.data
  },
}

export const facilitiesAPI = {
  getBuildings: async () => {
    const response = await apiClient.get('/api/dorm/buildings/')
    return response.data.results || response.data
  },

  createBuilding: async (data) => {
    const response = await apiClient.post('/api/dorm/buildings/', data)
    return response.data
  },

  updateBuilding: async (id, data) => {
    const response = await apiClient.patch(`/api/dorm/buildings/${id}/`, data)
    return response.data
  },

  deleteBuilding: async (id) => {
    const response = await apiClient.delete(`/api/dorm/buildings/${id}/`)
    return response.data
  },

  getRooms: async () => {
    const response = await apiClient.get('/api/dorm/rooms/')
    return response.data.results || response.data
  },

  createRoom: async (data) => {
    const response = await apiClient.post('/api/dorm/rooms/', data)
    return response.data
  },

  updateRoom: async (id, data) => {
    const response = await apiClient.patch(`/api/dorm/rooms/${id}/`, data)
    return response.data
  },

  deleteRoom: async (id) => {
    const response = await apiClient.delete(`/api/dorm/rooms/${id}/`)
    return response.data
  },

  getAssignments: async () => {
    const response = await apiClient.get('/api/dorm/assignments/')
    return response.data.results || response.data
  },

  assignRoom: async (data) => {
    const response = await apiClient.post('/api/dorm/assignments/', data)
    return response.data
  },

  unassignRoom: async (id) => {
    const response = await apiClient.delete(`/api/dorm/assignments/${id}/`)
    return response.data
  },
}

export const activitiesAPI = {
  getTours: async () => {
    const response = await apiClient.get('/api/tours/')
    return response.data.results || response.data
  },

  createTour: async (data) => {
    const response = await apiClient.post('/api/tours/', data)
    return response.data
  },

  updateTour: async (id, data) => {
    const response = await apiClient.patch(`/api/tours/${id}/`, data)
    return response.data
  },

  deleteTour: async (id) => {
    const response = await apiClient.delete(`/api/tours/${id}/`)
    return response.data
  },

  getTourEnrollments: async (tourId) => {
    const response = await apiClient.get(`/api/tour-enrollments/?tour=${tourId}`)
    return response.data.results || response.data
  },

  enrollTourSection: async (tourId, sectionId) => {
    const response = await apiClient.post('/api/tour-enrollments/', {
      tour: tourId,
      section: sectionId
    })
    return response.data
  },

  enrollStudentInTour: async (data) => {
    const response = await apiClient.post('/api/tour-enrollments/', data)
    return response.data
  },

  removeTourEnrollment: async (enrollmentId) => {
    const response = await apiClient.delete(`/api/tour-enrollments/${enrollmentId}/`)
    return response.data
  },

  createTourPayment: async (data) => {
    const response = await apiClient.post('/api/tour-payments/', data)
    return response.data
  },

  getTourPaymentStatus: async (enrollmentId) => {
    const response = await apiClient.get(`/api/tour-payments/?tour_enrollment=${enrollmentId}`)
    return response.data.results || response.data
  },

  getGraduationEvents: async () => {
    const response = await apiClient.get('/api/graduation-events/')
    return response.data.results || response.data
  },

  createGraduation: async (data) => {
    const response = await apiClient.post('/api/graduation-events/', data)
    return response.data
  },

  updateGraduation: async (id, data) => {
    const response = await apiClient.patch(`/api/graduation-events/${id}/`, data)
    return response.data
  },

  deleteGraduation: async (id) => {
    const response = await apiClient.delete(`/api/graduation-events/${id}/`)
    return response.data
  },

  getGraduationEnrollments: async () => {
    const response = await apiClient.get('/api/graduation-enrollments/')
    return response.data.results || response.data
  },

  enrollGraduation: async (data) => {
    const response = await apiClient.post('/api/graduation-enrollments/', data)
    return response.data
  },
}

export const configAPI = {
  getConfig: async () => {
    const response = await apiClient.get('/api/school-config/current/')
    return response.data
  },

  updateConfig: async (data) => {
    const response = await apiClient.patch('/api/school-config/current/', data, {
      headers: data instanceof FormData
        ? { 'Content-Type': undefined }
        : { 'Content-Type': 'application/json' }
    })
    return response.data
  },
}

export default apiClient