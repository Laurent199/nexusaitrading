# Deploying NEXUS to nexusautotrading.online

Architecture after deploy:

```
Browser/PWA ──► Vercel (Next.js)  ──► Render (FastAPI) ──► Supabase Postgres
                      │                    │
                      └── wss://api…/ws/*  └── https://bridge… ──► Cloudflare Tunnel ──► MT5 bridge :9000 (this PC)
```

Local services (collectors, predictor, evaluator, executor, reconciliation) keep
running on the trading PC and talk to Supabase + the local bridge directly —
they do not need to move.

## 1. Push the repo

```bash
git push origin main
```

## 2. API on Render

1. render.com → New → Web Service → connect `Laurent199/nexusaitrading`
2. Runtime: **Docker** (root `Dockerfile` already in repo — do not set a root dir)
3. Health check path: `/health`
4. Env vars (Environment tab):

| Key | Value |
|---|---|
| `API_SECRET_KEY` | generate: `python -c "import secrets;print(secrets.token_hex(32))"` |
| `BROKER_CREDENTIALS_ENCRYPTION_KEY` | generate: `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`; keep stable and separate from `API_SECRET_KEY` |
| `DATABASE_URL` | your Supabase `postgresql+asyncpg://…` URL (same as `apps/api/.env`) |
| `CORS_ORIGINS` | `https://www.nexusautotrading.online,https://nexusautotrading.online` |
| `TRADING_ENABLED` | `true` |
| `EXECUTION_MODE` | `automatic` |
| `MT5_BRIDGE_URL` | `https://bridge.nexusautotrading.online` (after step 4) |
| `MT5_BRIDGE_TOKEN` | same token as `integrations/mt5/python_bridge/.env` |
| `BROKER_CREDENTIALS_ENCRYPTION_KEY` | generate a stable Fernet key; keep it separate from `API_SECRET_KEY` |
| `HOSTED_MT5_PROVISIONING_TOKEN` | required only for hosted MT5 fleet provisioning; generate a long random token |
| `HOSTED_MT5_NODES` | stable hosted fleet node IDs, e.g. `eu-1` or `eu-1,eu-2`; default `node-1` |
| `BROKER_BRIDGES` | JSON map of normalized non-MT5 bridge URLs/tokens; omit until configured |
| `TWELVE_DATA_API_KEY` | your Twelve Data key |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` / `GROQ_API_KEY` / `DEEPSEEK_API_KEY` | whichever LLM provider you use (assistant) |

5. Render gives you `https://nexus-api-xxxx.onrender.com`. Add custom domain
   `api.nexusautotrading.online` in Render → it shows the CNAME to create.

## 3. Web on Vercel

1. vercel.com → Add New → Project → import `Laurent199/nexusaitrading`
2. Framework: **Next.js**; Root Directory: **`apps/web`**
3. Environment variable:
   - `NEXT_PUBLIC_API_URL` = `https://api.nexusautotrading.online/api/v1`
4. Deploy, then add domain `www.nexusautotrading.online` + apex in
   Project → Settings → Domains (Vercel shows the records to create).

## 4. DNS records (at your registrar / Cloudflare)

| Type | Name | Value |
|---|---|---|
| A | `@` | `76.76.21.21` (Vercel) |
| CNAME | `www` | `cname.vercel-dns.com` |
| CNAME | `api` | Render target shown in step 2.5 |

## 5. MT5 bridge tunnel (bridge.nexusautotrading.online)

The bridge must stay on the PC where MT5 runs. Expose it with a Cloudflare
Tunnel (free, stable hostname, no open ports):

1. Move the domain's nameservers to **Cloudflare** (free plan) — required for
   named tunnels. Import the zone, keep the A/CNAME records above.
2. On this PC: `winget install cloudflare.cloudflared` (or download the MSI).
3. `cloudflared tunnel login` → pick nexusautotrading.online
4. `cloudflared tunnel create nexus-mt5`
5. Create `~/.cloudflared/config.yml`:

```yaml
tunnel: nexus-mt5
credentials-file: C:\Users\kizzo\.cloudflared\<tunnel-id>.json
ingress:
  - hostname: bridge.nexusautotrading.online
    service: http://localhost:9000
  - service: http_status:404
```

6. `cloudflared tunnel route dns nexus-mt5 bridge.nexusautotrading.online`
7. Run it: `cloudflared tunnel run nexus-mt5` — or install as a service:
   `cloudflared service install` (run in an admin shell).

Security note: the bridge already requires `MT5_BRIDGE_TOKEN` for mutations;
the tunnel hostname is unguessable and TLS-terminated by Cloudflare.

## 6. Verify

```bash
curl https://api.nexusautotrading.online/health
curl https://bridge.nexusautotrading.online/health
```

Then open `https://www.nexusautotrading.online` → Install App button appears
(secure context = PWA install works on every platform).

## Notes

- Render free tier sleeps after ~15 min idle — first request takes ~30 s.
  A paid instance ($7/mo) stays warm.
- If the LLM assistant keys aren't set on Render, the assistant replies
  "AI assistant is not configured".
- `apps/api/.env` stays local-only for the services running on this PC.
- Before enabling account credentials, apply `apps/api/migrations/003_broker_credentials.sql`.
- For managed multi-user MT5 execution without user-run terminals, apply `apps/api/migrations/014_hosted_mt5.sql` and follow `docs/HOSTED_MT5_VPS.md`.
- Additional brokers use the normalized bridge contract in `docs/broker_bridges.md`; each bridge must be deployed and configured before its platform can connect or trade.
