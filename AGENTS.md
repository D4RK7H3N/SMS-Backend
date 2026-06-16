# Project Working Memory

## Goal
Rebuild School Management System as generic Electron desktop app with fast startup, role-based access (admin/staff), code-split routes, and branded splash screen.

## Constraints & Preferences
- Backend: Django REST Framework + PostgreSQL at `http://localhost:8000/api/`
- Frontend: React 18 + Vite + Tailwind CSS + Electron v42.2.0
- Token-based auth in `localStorage` as `authToken`
- Light-only theme — no `dark:` Tailwind variants
- All USAT/Sagay City College references removed (electron files, frontend, backend)
- School name global via `SchoolConfigContext` — defaults: "My School" / "SMS" / "School Management System"
- `configAPI.updateConfig` uses PATCH `/api/school-config/current/` (singleton, no ID)
- Dashboard must load fast — use stats endpoints, progressive rendering, code-split routes
- App must use HashRouter (file:// protocol can't use BrowserRouter)
- API 401 interceptor must use hash navigation on `file://` to avoid file load attempts
- Two roles: **admin** (`is_superuser=True`) and **staff** (`is_staff=True, is_superuser=False`)
- SchoolConfig endpoint is **admin-only** (`IsAdminUser` permission)
- Production output goes to `release/` (NOT `dist/` — collides with vite)
- Dev tools: F12 or Ctrl+Shift+I
- Splash screen shows on app start (520x360, branded, dark blue), min 10s display (SPLASH_MIN_MS=10000, fallback=13000)
- Login page has NO default credentials displayed

## Progress
### Done
- `frontend/electron/main.js` — splash window (520x360) created first, main window `show: false` with `paintWhenInitiallyHidden: true`; main window `ready-to-show` or `did-finish-load` triggers `showMainWindow()` with min 1s delay; `app.setAppUserModelId` (not `mainWindow.setAppUserModelId`); `resolveResourcePath` with multiple fallbacks; F12/Ctrl+Shift+I toggle; 4s fallback safety timer
- `frontend/electron/splash.html` — redesigned: deep navy gradient background with dot grid overlay; 110px circular seal SVG with graduation cap, curved text, gold glow; 10s progress bar animation; status cycles every 1.5s; footer with version/creator/copyright
- `frontend/electron/preload.js` — exposes `electronAPI`
- `frontend/package.json` — generic branding; `directories.output: "release"`; `files` specific (dist/index.html, dist/assets/**/*, electron/main.js, electron/preload.js, package.json); includes `electron/splash.html`
- `frontend/index.html` — has CSS-only initial loader with spinner; dispatches `app-ready` event
- `frontend/src/index.jsx` — `HashRouter`; `requestAnimationFrame` → `app-ready` event
- `frontend/src/services/api.js` — 401 interceptor: token check first, hash nav on `file://`
- `frontend/src/context/AuthContext.jsx` — `isAdmin`, `isSuperuser`, `role` ('admin'/'staff'/'user'); hash nav on logout
- `frontend/src/contexts/SchoolConfigContext.jsx` — defaults; handles 401 silently
- `frontend/src/App.jsx` — `React.lazy` for all pages; Suspense
- `frontend/src/layouts/MainLayout.jsx` — `filterGroups(groups, user)` for adminOnly items; role badge
- `frontend/src/pages/SchoolConfigPage.jsx` — admin guard
- `frontend/src/pages/DashboardPage.jsx` — stats endpoint, parallel fetches, per-card loading
- `frontend/src/utils/cache.js` — `cachedFetch`, in-flight de-dup, TTL
- `frontend/src/pages/LoginPage.jsx` — default credentials box removed (no more "admin / admin123" hint)
- `school_pos/school_config/views.py` — `permission_classes = [IsAdminUser]`
- Deleted stray `frontend/build/` folder
- Built: `release/School Management System Setup 1.0.0.exe` (183 MB), `release/win-unpacked/`

### In Progress
- (none) — awaiting verification

### Blocked
- (none)

## Key Decisions
- `app.setAppUserModelId` not `mainWindow.setAppUserModelId` (BrowserWindow has no such method) — unhandled rejection crashed main process with modern Node
- HashRouter required for `file://` protocol — BrowserRouter causes "Failed to load URL: file:///C:/login"
- API 401 interceptor redirects via hash on `file://`, full URL otherwise
- SchoolConfig admin-only on backend + admin guard in SchoolConfigPage
- Two-role system uses Django's built-in `is_superuser`/`is_staff`
- Splash screen approach: 520x360 splash created FIRST, main window created `show: false` with `paintWhenInitiallyHidden: true` (paints in background while splash covers), splash closes + main maximized when main is `ready-to-show` or `did-finish-load` AND at least 10s elapsed since app start. Fallback: 13s safety timer always shows main regardless
- Splash min display time of 10s guarantees branding visibility even when app loads fast
- Output dir changed from `dist/` to `release/` — was causing recursive pollution
- Code-split routes via `React.lazy` — initial bundle 241 kB vs 539 kB
- Login page no longer shows default credentials — production app should not expose demo creds in UI

## Next Steps
- Test the built `release/win-unpacked/School Management System.exe` portable on Windows
- Verify splash shows for ~1s, then main window appears maximized
- Verify login page no longer shows "admin / admin123" hint
- Verify admin vs staff menu filtering works with real staff user account
- (none urgent)

## Critical Context
- Backend: `school_pos/.venv/Scripts/python.exe manage.py runserver 0.0.0.0:8000`
- DB: PostgreSQL, user=`postgres`, password=`darkzhen`, DB=`SMSS`
- Electron v42.2.0, Node.js compatible with Windows 7
- API token: `66dfedacc3698ef1cda21d908c819b3634022168`
- SchoolConfiguration model is singleton (pk=1)
- Backend has `/api/students/statistics/` endpoint at `school_pos/api/views.py:393` returning: `total_students`, `active_students`, `active_dorm_students`, `total_balance`
- 401 in browser console for `localhost:8000/api/school-config/current/` is expected for non-admins (silent fallback to defaults)
- `package.json` `name` is now `"school-management-system"`, `appId` is `com.sms.schoolmanagementsystem`, `productName` is `School Management System`
- Splash sequence: app ready → createSplashWindow() → createMainWindow() (hidden) → loadFile/loadURL → ready-to-show → wait 1s minimum → showMainWindow(): hide+close splash, show+maximize main
- Bundle filenames change per build (vite hash): `index-DF-LDB-S.js` latest

## Relevant Files
- `frontend/electron/main.js` — splash logic, F12 toggle, `app.setAppUserModelId`, `resolveResourcePath`, min-1s + 4s-fallback splash close
- `frontend/electron/splash.html` — branded splash with spinner animation
- `frontend/electron/preload.js` — exposes `electronAPI` with platform/versions/openExternal/minimize/maximize/close/getAppVersion
- `frontend/package.json` — name/productName/appId/shortcutName genericized; `directories.output: "release"`; `files` includes `electron/splash.html`
- `frontend/index.html` — CSS-only initial loader, dispatches `app-ready` event
- `frontend/src/index.jsx` — `HashRouter`, `requestAnimationFrame` → `app-ready`
- `frontend/src/services/api.js` — 401 interceptor
- `frontend/src/context/AuthContext.jsx` — role system
- `frontend/src/contexts/SchoolConfigContext.jsx` — defaults; 401 silent
- `frontend/src/App.jsx` — `React.lazy` for all 18 page imports
- `frontend/src/layouts/MainLayout.jsx` — `filterGroups`, role badge
- `frontend/src/pages/SchoolConfigPage.jsx` — admin guard
- `frontend/src/pages/DashboardPage.jsx` — stats endpoint
- `frontend/src/pages/LoginPage.jsx` — NO default credentials box
- `frontend/src/utils/cache.js` — `cachedFetch`
- `frontend/release/School Management System Setup 1.0.0.exe` — built installer (183 MB)
- `frontend/release/win-unpacked/School Management System.exe` — portable
- `school_pos/school_config/views.py` — `permission_classes = [IsAdminUser]`
- `school_pos/api/views.py:393` — StudentViewSet.statistics()
