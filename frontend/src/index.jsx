import React from 'react'
import ReactDOM from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './context/AuthContext'
import { CampusProvider } from './context/CampusContext'
import { ThemeProvider } from './context/ThemeContext'
import { LoadingProvider } from './context/LoadingContext'
import { SchoolConfigProvider } from './contexts/SchoolConfigContext'
import { NotificationProvider } from './context/NotificationContext'
import './index.css'

document.documentElement.classList.remove('dark')

ReactDOM.createRoot(document.getElementById('root')).render(
  <ThemeProvider>
    <LoadingProvider>
      <HashRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <NotificationProvider>
          <AuthProvider>
            <CampusProvider>
              <SchoolConfigProvider>
                <App />
              </SchoolConfigProvider>
            </CampusProvider>
          </AuthProvider>
        </NotificationProvider>
      </HashRouter>
    </LoadingProvider>
  </ThemeProvider>
)

requestAnimationFrame(() => {
  window.dispatchEvent(new Event('app-ready'))
})