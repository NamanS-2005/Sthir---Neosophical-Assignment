# Stillpoint

Stillpoint is a sessions marketplace for live meditation, breathwork, movement, and sound sessions. Visitors can search the catalog and see session details. Attendees can reserve a spot and manage their profile. Creators can publish, edit, and archive their own sessions and see who booked them.

## Run locally

You’ll need Docker Desktop or Docker Engine with Docker Compose. Clone the repository using its GitHub URL and open the checkout:

```sh
git clone <repository-url> stillpoint
cd stillpoint
```

Start the stack:

```sh
docker compose up --build
```

Open [Stillpoint](http://localhost:8080). The first build compiles a pinned MinIO Community release from source, so it can take several minutes. Django applies migrations and creates the demo catalog on startup. PostgreSQL and MinIO data persist in named volumes across restarts.

The default configuration binds Nginx to localhost and enables two local demo accounts. To configure external providers, copy `.env.example` to `.env` in the repository root. Use `cp .env.example .env` on macOS/Linux or `Copy-Item .env.example .env` in PowerShell.

If you change `APP_PORT`, also change `PUBLIC_ORIGIN` to match the address you open in the browser. Use the same hostname throughout the OAuth flow. Run `docker compose up --build -d` after changing environment values, or `docker compose down` to stop the app.

## Demo the booking flow

1. Open the catalog, select a category, and use search to find a session.
2. Select **Sign in → Demo creator → New session**. Set a future start time, a capacity of two, and a price of zero. You can attach a JPEG, PNG, or WebP cover.
3. Publish the session. Edit its title in **My sessions** and save.
4. Sign out using the icon next to your avatar. Find the new session in the catalog, select **Sign in to book**, and choose **Demo attendee**. Select **Book now** and open **My bookings**.
5. Check the new reservation under **Active** and the seeded completed booking under **Past**. Open **Profile** to change the display name or upload an avatar.
6. Sign out, then return as **Demo creator**. Open **Bookings** and filter by your new session. Archive the session under **My sessions**. The public listing disappears and the attendee retains the booking.

## GitHub OAuth

1. In GitHub, open **Settings → Developer settings → OAuth Apps → New OAuth App**. Set the homepage URL to `http://localhost:8080` and the authorization callback URL to `http://localhost:8080/api/auth/github/callback/`. [GitHub OAuth app setup](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app)
2. Put the app’s client ID and generated client secret in `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in `.env`.
3. Set `GITHUB_CREATOR_IDS` to the comma-separated numeric IDs of the GitHub accounts you authorize as creators. Get an account ID from `https://api.github.com/users/USERNAME` using its `id` field. Every other GitHub identity gets the attendee role. Create a session as the allowlisted creator and use a second GitHub identity to book it.
4. Restart with `docker compose up -d`, then choose **Continue with GitHub**. Set `DEMO_MODE=false` when you want to require provider sign-in. On a fresh database with demo mode off, the catalog starts empty until a creator publishes a session.

Django validates the OAuth state, exchanges the code with GitHub using PKCE, and identifies the account by its immutable GitHub ID. Django issues a five-minute JWT access token held in browser memory and a rotating seven-day refresh token in an HttpOnly cookie. Refresh and logout require a CSRF token, and logout revokes the refresh token.

## Stripe test checkout

1. Get a test secret key from the Stripe Dashboard and set `STRIPE_SECRET_KEY`. Install the [Stripe CLI](https://docs.stripe.com/stripe-cli) and authenticate it to the same account.
2. Run the following command and copy its `whsec_…` signing secret to `STRIPE_WEBHOOK_SECRET` in `.env`. Keep the listener running and recreate the backend with `docker compose up -d backend`.

   ```sh
   stripe listen --events checkout.session.completed,checkout.session.expired --forward-to http://localhost:8080/api/payments/webhook/
   ```

3. As a creator, publish a session priced at least $0.50 with a start time at least an hour in the future. As an attendee, book it and use Stripe’s test card `4242 4242 4242 4242`, any future expiry, and any three-digit CVC. Return to **My bookings** and check that the status becomes **Confirmed**. [Stripe test cards](https://docs.stripe.com/testing)

Paid bookings close 35 minutes before a session. A pending checkout reserves the seat during its 33-minute Stripe session. The signed Stripe webhook confirms payment or releases the seat on expiration. Free bookings confirm immediately. Once a seat is reserved, the creator can still edit the description, title, cover, category, and capacity within the number of reserved seats.

## Architecture

| Service | Responsibility |
| --- | --- |
| `proxy` | Public Nginx ingress, same-origin API routes, request size limits, and IP-based limits on auth, booking, and upload routes |
| `frontend` | A client-rendered React/Vite build served by Nginx with SPA routing |
| `backend` | Django and DRF on Gunicorn, OAuth and JWT, creator permissions, bookings, Stripe webhooks, and image handling |
| `db` | PostgreSQL accounts, sessions, bookings, and shared DRF throttle cache |
| `storage` | Private MinIO bucket for creator covers and avatars, built from the pinned upstream Community release |

The API locks the session row while allocating seats and enforces one active reservation per attendee and session in PostgreSQL. Creator queries are scoped to their own sessions. The backend checks image type, size, and dimensions, re-encodes images as JPEG, and serves them through same-origin media URLs. Uploaded images are public to anyone with their media URL. MinIO and PostgreSQL have no host ports in Compose.

The proxy allows short bursts and applies limits of 30 requests per minute per IP on authentication routes and 60 per minute on booking and upload routes. DRF also applies per-account limits of 20 booking actions and 12 uploads per minute. Exceeding a limit returns HTTP 429.

| API routes | Access |
| --- | --- |
| `/api/sessions/`, `/api/sessions/:id/`, `/api/health/` | Public catalog, detail, and health |
| `/api/auth/github/`, `/api/auth/github/callback/`, `/api/auth/refresh/`, `/api/auth/logout/` | Sign-in and token lifecycle |
| `/api/profile/`, `/api/uploads/` | Signed-in accounts |
| `/api/sessions/:id/book/`, `/api/bookings/`, `/api/bookings/:id/checkout/` | Attendee reservations |
| `/api/creator/sessions/`, `/api/creator/sessions/:id/`, `/api/creator/bookings/` | Creator-owned sessions and booking overview |
| `/api/payments/webhook/` | Stripe-signed events |

For a public deployment, terminate HTTPS at your ingress, restrict access to the Compose proxy to that ingress, and use your HTTPS domain for `PUBLIC_ORIGIN` and its hostname for `DJANGO_ALLOWED_HOSTS` (keep `127.0.0.1` for container health checks). Set `COOKIE_SECURE=true` and `DEMO_MODE=false`, replace default secrets and storage/database passwords, register the matching HTTPS OAuth callback, and configure the Stripe test webhook for the HTTPS origin. The sample proxy is configured for the local single-host stack.

## Verify

```sh
docker compose config --quiet
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test marketplace
```

The backend suite covers creator ownership, CRUD, duplicate and concurrent reservations, dashboard visibility, profile restrictions, upload validation, rate limits, CSRF and refresh rotation, mocked GitHub identity exchange, and Stripe webhook signature and replay handling.

The hero and category photography are original assets made with the built-in ImageGen tool and saved under `frontend/public/images/`. See [asset prompts](frontend/ASSETS.md).
