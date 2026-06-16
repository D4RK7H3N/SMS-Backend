# School Management System - Frontend

A React + Vite + Tailwind CSS frontend for the School Management System, wrapped in Electron for Windows desktop deployment.

## Tech Stack

| Technology | Version | Purpose |
|------------|---------|---------|
| React | 18.x | UI Framework |
| Vite | 8.0.x | Build Tool |
| Tailwind CSS | 3.x | Styling (light-only) |
| React Router | 6.x | Navigation |
| Lucide React | 0.263.x | Icons |
| Axios | latest | API client |
| Electron | 42.x | Desktop App |
| electron-builder | 26.x | NSIS installer |

## Project Structure

```
frontend/
├── electron/
│   ├── main.js           # Electron main process (app.getAppPath() for prod)
│   ├── preload.js        # Context bridge
│   └── splash.html       # Animated splash screen
├── src/
│   ├── components/
│   │   ├── ActionButton.jsx
│   │   ├── PageHeader.jsx
│   │   ├── Receipt.jsx
│   │   ├── StatusBadge.jsx
│   │   ├── StudentCard.jsx
│   │   ├── LoadingSpinner.jsx
│   │   └── ErrorMessage.jsx
│   ├── contexts/
│   │   ├── AuthContext.jsx        # Token auth state
│   │   └── SchoolConfigContext.jsx  # School name + logo (global)
│   ├── layouts/
│   │   └── MainLayout.jsx         # Sidebar + header
│   ├── pages/                     # 18 page components
│   │   ├── LoginPage.jsx
│   │   ├── DashboardPage.jsx
│   │   ├── StudentsPage.jsx
│   │   ├── SectionsPage.jsx
│   │   ├── TracksPage.jsx
│   │   ├── CoursesPage.jsx
│   │   ├── EnrollPage.jsx
│   │   ├── DropoutsPage.jsx
│   │   ├── CashierPage.jsx
│   │   ├── TuitionPage.jsx
│   │   ├── RevenuePage.jsx
│   │   ├── PendingPaymentsPage.jsx
│   │   ├── SalesPage.jsx
│   │   ├── AssessmentsPage.jsx
│   │   ├── GraduationPage.jsx
│   │   ├── ToursPage.jsx
│   │   ├── DormPage.jsx
│   │   ├── SettingsPage.jsx
│   │   ├── SchoolConfigPage.jsx
│   │   └── ProfilePage.jsx
│   ├── services/
│   │   └── api.js                 # Django REST client (axios)
│   ├── App.jsx                    # Routes + TitleUpdater
│   ├── index.css                  # Global styles + print
│   └── index.jsx                  # Entry point (strips dark class on load)
├── build/                         # App icons (icon.ico, icon.png)
├── dist/                          # Build output
├── electron-builder.yml
├── index.html
├── package.json
├── postcss.config.js
├── tailwind.config.js
└── vite.config.js
```

## Installation

```bash
cd "C:\Users\DarkZhen\Documents\System Project\frontend"
npm install
```

## Scripts

| Command | Description |
|---------|-------------|
| `npm run dev` | Start Vite dev server at `http://localhost:5173` |
| `npm run build` | Build frontend to `dist/` |
| `npm run electron` | Launch Electron in dev mode (loads dist/) |
| `npm run electron:dev` | Run Vite + Electron together |
| `npm run build:win` | Build Windows installer (x64 + ia32) via electron-builder |
| `npm run pack` | Build unpacked Electron app (no installer) |
| `npm run dist` | Build Windows installer (alias for build:win) |

## Environment

The frontend expects the Django backend at `http://localhost:8000/api/`. Update the base URL in `src/services/api.js` if the backend runs elsewhere.

## API Service Layer

All HTTP calls go through `src/services/api.js`, which exposes typed modules:

```js
import { studentsAPI, academicAPI, financeAPI, activitiesAPI, facilitiesAPI, configAPI, authAPI, settingsAPI } from '../services/api'

// Each module exports methods like:
await studentsAPI.getAll()
await studentsAPI.create({...})
await studentsAPI.patch(id, {...})
await academicAPI.getSections()
await financeAPI.createPayment({...})
await configAPI.updateConfig({...})
```

Axios interceptors handle:
- Automatic `Authorization: Token <token>` header from `localStorage.authToken`
- 401 responses auto-redirect to `/login`
- JSON and multipart/form-data Content-Type switching for logo uploads

## School Branding

The frontend reads school branding from `SchoolConfigContext` (`src/contexts/SchoolConfigContext.jsx`):

```js
import { useSchoolConfig } from '../contexts/SchoolConfigContext'

const { schoolName, schoolShortName, schoolLogo, schoolTagline } = useSchoolConfig()
```

Defaults:
- `schoolName` = "My School"
- `schoolShortName` = "SMS"
- `schoolTagline` = "School Management System"

The `TitleUpdater` component sets `document.title` per route (e.g. `Dashboard | My School`).

## Light-Only Theme

This project is light-only:
- `tailwind.config.js` does **not** include `darkMode: 'class'`
- `ThemeContext` is a stub returning `{ isDark: false, toggleTheme: () => {} }`
- `<html>` is force-stripped of any `dark` class on load
- No theme toggle exists in the Settings page
- All Tailwind dark variants have been removed from JSX

To re-enable dark mode, set `darkMode: 'class'` in `tailwind.config.js` and reintroduce the `dark:` variants per page.

## Print Formats

| Format | Use Case | Component |
|--------|----------|-----------|
| 80mm thermal receipt | Cashier transactions | `Receipt type="receipt"` |
| A4 official receipt | Official transactions | `Receipt type="official"` |
| A4 enrollment form | Student registration | `StudentCard` |

## Browser / OS Support

- Chrome 90+, Firefox 88+, Edge 90+, Safari 14+ (web mode)
- Windows 7, 10, 11 (Electron mode)
