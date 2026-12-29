# Sthir

Sthir is a sessions marketplace for live meditation, breathwork, movement, and sound sessions. Visitors can search the catalog and see session details. Attendees can reserve a spot and manage their profile. Creators can publish, edit, and archive their own sessions and see who booked them.

![Sthir's public catalog with category filters, search, and upcoming sessions](docs/screenshots/catalog.jpg)

## Run locally

You’ll need Docker Desktop or Docker Engine with Docker Compose. Clone the repository using its GitHub URL and open the checkout:

```sh
git clone https://github.com/NamanS-2005/Sthir---Neosophical-Assignment.git sthir
cd sthir
```

Start the stack:

```sh
docker compose up --build
```

Open [Sthir](http://localhost:8080). The first build compiles a pinned MinIO Community release from source, so it can take several minutes. Django applies migrations and creates the demo catalog on startup. PostgreSQL and MinIO data persist in named volumes across restarts.

The default configuration binds Nginx to localhost and enables two local demo accounts. To configure external providers, copy `.env.example` to `.env` in the repository root. Use `cp .env.example .env` on macOS/Linux or `Copy-Item .env.example .env` in PowerShell.

The demo accounts let you inspect the marketplace before configuring providers. Set the GitHub and Razorpay variables below to enable OAuth sign-in and test checkout. After applying credentials, reload any open browser tab.

If you change `APP_PORT`, also change `PUBLIC_ORIGIN` to match the address you open in the browser. Use the same hostname throughout the OAuth flow. Run `docker compose up --build -d` after changing environment values, or `docker compose down` to stop the app.

## Demo the booking flow

1. Open the catalog, select a category, and use search to find a session.
2. Select **Sign in → Sign in as a creator → Demo creator → New session**. Set a future start time, a capacity of two, and a price of zero. You can attach a JPEG, PNG, or WebP cover.
3. Publish the session. Edit its title in **My sessions** and save.
4. Sign out using the icon next to your avatar. Find the new session in the catalog, select **Sign in to book**, and choose **Demo attendee**. Select **Book now** and open **My bookings**.
5. Check the new reservation under **Active** and the seeded completed booking under **Past**. Open **Profile** to change the display name or upload an avatar.
6. Sign out, then return as **Demo creator**. Open **Bookings** and filter by your new session. Archive the session under **My sessions**. The public listing disappears and the attendee retains the booking.

## GitHub OAuth

1. In GitHub, open **Settings → Developer settings → OAuth Apps → New OAuth App**. Set the homepage URL to `http://localhost:8080` and the authorization callback URL to `http://localhost:8080/api/auth/github/callback/`. [GitHub OAuth app setup](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app)
2. Put the app’s client ID and generated client secret in `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in `.env`.
3. Restart with `docker compose up -d`. New users choose a role under **Sign up** and register with GitHub. Returning users choose the same role under **Sign in**. From a demo dashboard, select **Use my GitHub account** to open that role's sign-in page. Set `DEMO_MODE=false` when you want to require GitHub authentication.
4. Leave `GITHUB_CREATOR_IDS` blank for open creator registration with GitHub. To limit creator registration, set it to a comma-separated list of approved GitHub IDs. An approved attendee can explicitly move to the creator role through **Creator sign-up**. The sign-in flow always checks the existing role. Users can find their GitHub ID under **Profile**.

| Role | Sign in | Sign up |
| --- | --- | --- |
| Attendee | `/attendee/sign-in` | `/attendee/sign-up` |
| Creator | `/creator/sign-in` | `/creator/sign-up` |

Django stores the selected portal and action in the OAuth session, validates the callback state, and uses PKCE to exchange the code. It identifies each account by its immutable GitHub ID. Django issues a five-minute JWT access token held in browser memory and a rotating seven-day refresh token in an HttpOnly cookie. Refresh and logout require a CSRF token, and logout revokes the refresh token.

## Razorpay test checkout

1. Sign in to the [Razorpay Dashboard](https://dashboard.razorpay.com), switch to **Test Mode**, and generate API keys under **Account & Settings → API Keys**. Put the Key ID beginning with `rzp_test_` and its Key Secret into `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` in `.env`. Apply the settings with `docker compose up -d backend`.
2. As an attendee, open **Evening Sound Bath** (₹499) and select **Prepare Razorpay checkout**, then **Open Razorpay checkout**. The hosted page opens in a new tab. Complete a test payment using a method listed in Razorpay's testing guide. [Razorpay test payments](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/#test-the-integration)
3. Return to Sthir and select **Check payment status**. The booking shows **Confirmed** after Django fetches the Payment Link and verifies the amount paid.
4. For a public demo, configure a Test Mode webhook in Razorpay with `https://YOUR_DOMAIN/api/payments/webhook/` and subscribe to `payment_link.paid`, `payment_link.expired`, and `payment_link.cancelled`. Set the same signing secret in `RAZORPAY_WEBHOOK_SECRET` and restart the backend. The webhook updates bookings even when attendees close the browser.

Paid bookings close 35 minutes before a session. An unpaid link reserves the seat for 33 minutes. A verified expiration or cancellation releases the seat. Local test mode checks the provider when the attendee requests a status update. Free bookings confirm immediately. Creators can edit the description, title, cover, category, and capacity within the number of reserved seats.

## Architecture

| Service | Responsibility |
| --- | --- |
| `proxy` | Public Nginx ingress, same-origin API routes, request size limits, and IP-based limits on auth, booking, and upload routes |
| `frontend` | A client-rendered React/Vite build served by Nginx with SPA routing |
| `backend` | Django and DRF on Gunicorn, OAuth and JWT, creator permissions, bookings, Razorpay webhooks, and image handling |
| `db` | PostgreSQL accounts, sessions, bookings, and shared DRF throttle cache |
| `storage` | Private MinIO bucket for creator covers and avatars, built from the pinned upstream Community release |

The API locks the session row while allocating seats and enforces one active reservation per attendee and session in PostgreSQL. Creator queries are scoped to their own sessions. The backend checks image type, size, and dimensions, re-encodes images as JPEG, and serves them through same-origin media URLs. Uploaded images are public to anyone with their media URL. MinIO and PostgreSQL have no host ports in Compose.

The proxy allows short bursts and applies limits of 30 requests per minute per IP on authentication routes and 60 per minute on booking and upload routes. DRF also applies per-account limits of 20 booking actions and 12 uploads per minute. Exceeding a limit returns HTTP 429.

| API routes | Access |
| --- | --- |
| `/api/sessions/`, `/api/sessions/:id/`, `/api/health/` | Public catalog, detail, and health |
| `/api/auth/github/`, `/api/auth/github/callback/`, `/api/auth/refresh/`, `/api/auth/logout/` | Role-based sign-in, sign-up, and token lifecycle |
| `/api/profile/`, `/api/uploads/` | Signed-in accounts |
| `/api/sessions/:id/book/`, `/api/bookings/`, `/api/bookings/:id/checkout/`, `/api/bookings/:id/payment-status/` | Attendee reservations and payment verification |
| `/api/creator/sessions/`, `/api/creator/sessions/:id/`, `/api/creator/bookings/` | Creator-owned sessions and booking overview |
| `/api/payments/webhook/` | Razorpay-signed events |

For a public deployment, terminate HTTPS at your ingress, restrict access to the Compose proxy to that ingress, and use your HTTPS domain for `PUBLIC_ORIGIN` and its hostname for `DJANGO_ALLOWED_HOSTS` (keep `127.0.0.1` for container health checks). Set `COOKIE_SECURE=true` and `DEMO_MODE=false`, replace default secrets and storage/database passwords, register the matching HTTPS OAuth callback, and configure the Razorpay test webhook for the HTTPS origin. The sample proxy is configured for the local single-host stack.

## Verify

```sh
docker compose config --quiet
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test marketplace
```

The backend suite covers creator ownership, CRUD, duplicate and concurrent reservations, dashboard visibility, profile restrictions, upload validation, rate limits, CSRF and refresh rotation, role-specific OAuth signup and sign-in with mocked GitHub responses, and Razorpay payment verification and webhook signatures.

## Screenshots

### Role-based sign-up

![Sthir's sign-up page with separate attendee and creator options](docs/screenshots/role-signup.jpg)

### Dashboards

| Creator sessions | Attendee bookings |
| --- | --- |
| ![Creator dashboard with session details and edit and archive controls](docs/screenshots/creator-dashboard.jpg) | ![Attendee dashboard with active and past booking tabs and confirmed reservations](docs/screenshots/attendee-bookings.jpg) |

The hero and category photography are original assets made with the built-in ImageGen tool and saved under `frontend/public/images/`. See [asset prompts](frontend/ASSETS.md).
