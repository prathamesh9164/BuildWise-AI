# Phase 14B — Cross-Origin Authentication & Reload Fix Report

> **Report Date**: 2026-12-15 | **Frontend**: `*.pages.dev` | **Backend**: `*.onrender.com`

---

## 1. Root Cause Recap (Phase 14A)

- `buildwise_refresh_token` (`HttpOnly; Secure; SameSite=None`) is sent by browsers on cross-origin `POST /api/v1/auth/refresh` requests from `*.pages.dev` to `*.onrender.com`.
- However, on a full browser reload (`F5`), `inMemoryCsrfToken` was cleared and JavaScript on `*.pages.dev` could not read `document.cookie` for `buildwise_csrf_token` set on `*.onrender.com`, causing `POST /api/v1/auth/refresh` to fail with `403 CSRF validation failed.`

---

## 2. Implemented Solution

1. **Backend (`GET /api/v1/auth/csrf`)** in `backend/app/api/auth.py`:
   - Strictly validates `Origin` (or `Referer` origin) against `CORS_ORIGINS` (`_validate_allowed_origin(request, require_in_prod=True)`). Disallowed or missing origins in production receive `403 Forbidden`.
   - Returns the existing `buildwise_csrf_token` cookie value (or issues a fresh one if absent) in JSON without ever returning access or refresh tokens.
   - Because `CORSMiddleware` restricts `Access-Control-Allow-Origin` to `CORS_ORIGINS`, third-party origins cannot read the response.
2. **Origin Enforcement on Mutating Auth Endpoints**:
   - `POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout` also validate `Origin` against `CORS_ORIGINS` in addition to double-submit CSRF (`csrf_cookie == x_csrf_token`).
3. **Frontend (`frontend/src/services/apiClient.ts`)**:
   - When `refreshSession()` runs on app mount (`F5` reload) and `getCsrfCookie()` is `null`, it calls `GET /api/v1/auth/csrf` (`credentials: "include"`), stores the returned token in `inMemoryCsrfToken`, and sends `X-CSRF-Token` on `POST /api/v1/auth/refresh`.
   - Refresh tokens and access tokens are **never** stored in `localStorage` or `sessionStorage`.

---

## 3. Verification

- Verified in `test_cross_origin_csrf_bootstrap_reload_and_origin_enforcement` (`backend/tests/test_r2_and_csrf_reload.py`):
  - Disallowed `Origin` rejected (`403`) on `/csrf` and `/refresh`.
  - Invalid `X-CSRF-Token` rejected (`403`).
  - Allowed `Origin` (`https://buildwise-ai.pages.dev`) bootstraps CSRF via `/api/v1/auth/csrf` and rotates refresh + access tokens via `/api/v1/auth/refresh` (`200 OK`).
