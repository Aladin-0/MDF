# MediFlow (MDF) — Production Deployment Guide

Read this fully before deploying. Last verified deploy: **2026-11-12**, server moved `d065f12` → `d83c0e4`
(backup: `/mediflow/backups/deploy_20261112_195318/`). Newest deploy: **2026-12-01 (2nd)**, `83f2a80e` → `a407327e` (Expiry Challan Phase 1 & 2 + `inventory.0035_expiry_challan` 1-year archive; medicine search `C,`/`C:` fuzzy + alias + inventory fixes; billing Back/reload fix; Add New Customer error + duplicate button fix; Billing Calculator `Alt+K` + mobile button; see §7). Before it: **2026-12-01**, `b8fff3e1` → `567f5bfc` (frontend-only: delete server draft on `closeDraft` and prevent `useAutosaveDraft` 2s/in-flight race after billing; see §7). Before it: **2026-11-30 (6th)**, `f61b5da2` → `b8fff3e1` (Marg import: renumber duplicate Sales/SalesReturn numbers; exclude `ROUND OFF` from Marg `sales_billed` total & include income-grouped party ledgers; verified full Sai Medical 3-file import check; see §7). Before it: **2026-11-30 (5th)**, `8666d12f` → `f61b5da2` (1-click bulk action `bulkNeeds`). Before it: **2026-11-30 (4th)**, `99fa0f6c` → `8666d12f` (stock import by header name, not position; Sai Medical outlet fix; see §7). Before it: **2026-11-30 (3rd)**, `fb2d3042` → `99fa0f6c` (Update customers & bills from Marg). Before it: **2026-11-28 (2nd)**, `973dbb8` → `e017296` (GST; migration `reports.0011`; GST report backfill; see §7). Before it: **2026-11-28**, `6103fc8` → `973dbb8` (quotation save; invoice printing; migration `billing.0032`). Before it: **2026-11-26 (2nd)**, `fcdd652` → `6103fc8` (A4 invoice layout and totals, frontend only). Before it: `02dc239` → `fcdd652` (billing discounts; migration `billing.0031`; see §7). Before it: **2026-11-25 (4th)**, `6e5a428` → `02dc239` (free-only purchase lines, simpler shop form; see §7. The earlier 3rd deploy: Credit page per outlet, cost on reloaded history, purchase taxable. The Phase 4 compose changes of the first 2026-11-24 deploy are still in place).

> **Never put the SSH password in this file or in git.** Ask the user for it each time.

## 🔒 GOLDEN RULE: ALWAYS USE THE SERVER'S OWN CONFIGURATION FILES

The production server runs correctly with its **own** configuration. Deploy *into* that configuration; never replace it
with the repo/dev versions and never "fix" it to match git. The user has explicitly required this.

Server config files that must be used exactly as they are on the server (all in `/mediflow`):

| File | Why it must stay as-is |
|---|---|
| `docker-compose.yml` | Prod version: gunicorn (gthread, 3 workers x 4 threads), `settings.prod`, frontend built once in the image (`build.args.NEXT_PUBLIC_API_URL`) and started with `npm start`, postgres 15 with memory settings, redis with a 256 MB cap, log rotation, plain `mediflow_*` volumes, only nginx published (8090). Differs from git on purpose (Phase 4 changes of 2026-11-24, see §7). |
| `.env` (root) | Postgres credentials, Django secret, domain/CORS, API URLs, `GEMINI_API_KEY`. |
| `apps/backend/.env` | Backend env (bind-mounted read-only + `env_file`). |
| `apps/frontend/.env.local` | Frontend env (bind-mounted read-only + `env_file`). |
| `apps/backend/mediflow/settings/base.py` | Bind-mounted into the backend container, so the server copy is what actually runs. |
| `nginx/nginx.conf` | MediFlow's inner nginx (port 8090). |
| outer `saudapakka_nginx` `/etc/nginx/conf.d/default.conf` | Public domain routing to :8090 — belongs to the other project; read-only for us. |

How to apply the rule on every deploy:
1. **Back up these files first** (Step 1 copies them into the backup dir).
2. Only pull with `git pull --ff-only`; check first that incoming commits don't touch any file in the table (Step 0 command).
3. **After the pull, `diff` each config against the backup copy and confirm identical** (Step 2) — if anything changed, restore it from the backup before building.
4. Build/start with the server's compose file (`docker compose ...` run from `/mediflow` picks up that file). Never copy a compose/env/settings file from the dev machine to the server.
5. If a new feature genuinely needs a config change (new env var, new setting, new service), **stop and ask the user**, apply the minimal addition to the server file by hand, and record it in the Deploy history table.

---

## 1. Server layout (the facts that matter)

| Item | Value |
|---|---|
| Host | `root@72.61.246.159` (hostname `srv1235340`, Ubuntu, 31 GB RAM, ~367 GB disk) |
| Repo path | `/mediflow` |
| Git remote on server | `origin` = `https://github.com/Aladin-0/MDF.git`, branch `main` |
| Compose project name | `mediflow` (working dir `/mediflow`) |
| Docker Compose | v5 (`docker compose`, not `docker-compose`) |
| MediFlow public port | `8090` → `mediflow_nginx` |
| Domain / outer proxy | `manavatapharma.in` → **`saudapakka_nginx`** (ports 80/443) → `proxy_pass http://72.61.246.159:8090` |

### MediFlow containers (project `mediflow`)
`mediflow_frontend` (Next.js, :3000 internal) · `mediflow_backend` (Django+gunicorn, :8000 internal) ·
`mediflow_celery` · `mediflow_nginx` (8090→80) · `mediflow_postgres` (postgres:15-alpine) · `mediflow_redis`

### ⚠️ SHARED SERVER — DO NOT TOUCH
A completely separate project, **saudapakka**, runs on the same host and owns ports **80, 443, 3000, 8000, 5433**:
`saudapakka_backend`, `saudapakka_frontend`, `saudapakka_nginx`, `saudapakka_stable_postgres`.
Also a host-level PostgreSQL 16 on :5432 and fail2ban. Rules:
- Never run `docker compose down`, `docker system prune`, `docker volume prune`, `docker rm/stop` on anything not named `mediflow_*`.
- Never edit `saudapakka_nginx` config (`/etc/nginx/conf.d/default.conf` inside it) — it is the public entry for MediFlow too.
- Always use `docker compose ... --no-deps <service names>` from `/mediflow` so only MediFlow services are affected.

### Docker volumes (hold ALL real data — never delete)
`mediflow_postgres_data` (database) · `mediflow_media_files` (uploads) · `mediflow_static_files` · `mediflow_redis_data`

---

## 2. The server config is intentionally different from git — preserve it

`/mediflow/docker-compose.yml` on the server is **modified relative to git** (`git status` shows ` M docker-compose.yml`).
It is the production config and it works. Differences vs the committed (dev) file:

- `postgres:15-alpine` (git says 17)
- backend runs `migrate && collectstatic && gunicorn ... --workers 3` with `DJANGO_SETTINGS_MODULE=mediflow.settings.prod` (git runs `runserver` + dev settings)
- no source-code bind mounts; only bind-mounts `apps/backend/mediflow/settings/base.py` and `apps/backend/.env` (read-only)
- frontend is BUILT in the image (compose passes `NEXT_PUBLIC_API_URL` as a build arg) and the container runs only `npm start` (since 2026-11-24; it used to rebuild on every start, ~40 s of blank site); it still mounts `apps/frontend/.env.local` read-only
- no published ports for backend/frontend (only nginx 8090)
- volumes are plain (`mediflow_postgres_data`, etc.), **not** `external`

Other server-only files (untracked / gitignored — leave them): `.env`, `apps/backend/.env`, `apps/frontend/.env.local`,
`docker-compose.yml.server_active`, `docker-compose.yml.prod_backup`, `backups/`, `import_data/`, several `scripts/*.py`,
`apps/backend/apps/accounts/{fresh_tally_migration,seed_ledgers}.py`.

**Consequences**
- Use `git pull --ff-only`. Do **not** `git checkout .`, `git reset --hard`, `git stash`, or `git clean` on the server
  (that would wipe the prod compose file). The only allowed `reset --hard` is a deliberate rollback (§6), and then restore
  the compose file from the backup dir afterwards.
- Before pulling, check whether incoming commits touch any of: `docker-compose.yml`, `apps/backend/mediflow/settings/base.py`,
  `nginx/nginx.conf`, `.env*`. If yes, **stop and reconcile by hand** — a plain pull will fail or clobber server config:
  `git diff --name-only HEAD origin/main | grep -E "docker-compose|settings/base|nginx|\.env"`
- `docker/backend.Dockerfile` and `docker/frontend.Dockerfile` ARE tracked and used by the server — changes there are applied on rebuild.

---

## 3. How to connect (no `sshpass` on the dev machine)

Use OpenSSH's askpass with the password in an env var. **No file may contain the password** (an auto-mode safety check
also blocks scripts that do): the two helper scripts hold no secret, and the password is passed as `MDF_PW=...` on each
command, never written to disk or git. Create the scripts in the session scratchpad and **delete them when finished**:

```bash
cat > $S/askpass.sh <<'EOF'
#!/bin/sh
echo "$MDF_PW"
EOF
cat > $S/rs.sh <<EOF
#!/bin/bash
export SSH_ASKPASS=$S/askpass.sh SSH_ASKPASS_REQUIRE=force DISPLAY=:0
exec ssh -o StrictHostKeyChecking=accept-new -o PreferredAuthentications=password,keyboard-interactive \
  -o PubkeyAuthentication=no -o ConnectTimeout=20 root@72.61.246.159 "\$@"
EOF
chmod 700 $S/askpass.sh $S/rs.sh
MDF_PW='<password from user>' $S/rs.sh 'hostname; docker ps --format "{{.Names}} {{.Status}}" | grep mediflow'
```
(Better long-term: have the user add an SSH key and switch to key auth.)

---

## 4. Deployment procedure (what was done on 2026-11-03)

Prereq: the code to deploy is **pushed to GitHub `origin/main`** (the server pulls from GitHub, not from the dev machine).
Local `origin` = `git@github.com:Aladin-0/MDF.git`. (Local also has a `deploy` remote → `mediflow-deployement.git`; the server does **not** use it.)

### Step 0 — Pre-flight (read-only)
```bash
cd /mediflow
git fetch origin
git log --oneline HEAD..origin/main                      # what's incoming
git diff --stat HEAD origin/main -- . ":(exclude)graphify-out" ":(exclude)*.md"
git diff --name-only HEAD origin/main | grep -E "docker-compose|settings/base|nginx|\.env"   # must be empty (see §2)
git diff --name-only HEAD origin/main | grep migrations   # review every new migration (esp. RunPython/data ones)
git diff HEAD origin/main -- docker/ apps/backend/requirements.txt
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8090/login     # baseline: expect 200
```

### Step 1 — Backup (do not skip)
```bash
cd /mediflow
TS=$(date +%Y%m%d_%H%M%S); B=/mediflow/backups/deploy_$TS; mkdir -p $B
git rev-parse HEAD > $B/git_head_before.txt
git diff > $B/server_local_changes.diff
cp -a docker-compose.yml .env nginx/nginx.conf $B/
cp -a apps/backend/.env $B/backend.env; cp -a apps/frontend/.env.local $B/frontend.env.local
cp -a apps/backend/mediflow/settings/base.py $B/settings_base.py
docker ps --format "{{.Names}} {{.Image}} {{.ID}}" | grep mediflow > $B/containers_before.txt
# tag the CURRENT images so rollback is instant
for i in backend frontend celery; do
  id=$(docker inspect mediflow_$i --format "{{.Image}}")
  docker tag $id mediflow-$i:pre_deploy_$TS; echo "mediflow-$i:pre_deploy_$TS = $id" >> $B/image_tags.txt
done
# database (custom format) + media volume
U=$(docker exec mediflow_postgres printenv POSTGRES_USER); D=$(docker exec mediflow_postgres printenv POSTGRES_DB)
docker exec mediflow_postgres pg_dump -U $U -d $D -Fc > $B/db_$TS.dump
cp $B/db_$TS.dump /mediflow/backups/pre_deploy_$TS.dump        # matches the naming used by earlier deploys
docker run --rm -v mediflow_media_files:/m:ro -v $B:/b alpine tar czf /b/media_$TS.tar.gz -C /m .
```
**Verify the dump** (note `-i`, otherwise stdin is empty and you get a false "0 entries"):
```bash
docker exec -i mediflow_postgres pg_restore -l < $B/db_$TS.dump | grep -c "TABLE DATA"   # should equal table count
docker exec mediflow_postgres psql -U $U -d $D -tAc "select count(*) from pg_stat_user_tables"
gzip -t $B/media_$TS.tar.gz && echo OK
```
Sizes for reference: DB dump ≈ 27 MB, media tar ≈ 630 MB. Disk is plentiful.

### Step 2 — Update code (fast-forward only)
```bash
cd /mediflow
git pull --ff-only origin main
git status --short                          # docker-compose.yml must still show " M"
# Golden rule check: every server config file must be byte-identical to the backup taken in Step 1
diff docker-compose.yml $B/docker-compose.yml && echo "compose unchanged"
diff .env $B/.env && diff apps/backend/.env $B/backend.env && diff apps/frontend/.env.local $B/frontend.env.local \
  && diff apps/backend/mediflow/settings/base.py $B/settings_base.py && diff nginx/nginx.conf $B/nginx.conf \
  && echo "ALL server configs unchanged"      # if ANY diff prints: restore that file from $B before continuing
docker compose config -q && echo compose-valid
```

### Step 3 — Build (old containers keep serving during this; ~4 min)
```bash
docker compose build backend celery frontend > $B/build.log 2>&1; echo exit=$?
```
Backend and celery share the same Dockerfile; frontend builds from repo root (`docker/frontend.Dockerfile`).

### Step 4 — Swap containers (only MediFlow app services)
```bash
docker compose up -d --no-deps backend celery frontend
```
- `backend` start command auto-runs `migrate --noinput` then `collectstatic` then gunicorn → watch `docker logs mediflow_backend`.
- `frontend` start command is `npm start` (the build happens in Step 3) → ready in a few seconds; wait for `✓ Ready` in `docker logs mediflow_frontend`.
- postgres/redis are NOT recreated (config unchanged) — their data and uptime are preserved.

### Step 5 — Restart MediFlow nginx (required)
Recreated containers get new internal IPs; nginx caches upstream DNS at start, so otherwise you get 502s.
```bash
docker restart mediflow_nginx
```

### Step 6 — Verify
```bash
docker ps --format "{{.Names}} {{.Status}}" | grep -E "mediflow|saudapakka"
for u in /login /api/v1/health/; do echo "$u $(curl -s -o /dev/null -w %{http_code} http://localhost:8090$u)"; done   # 200 200
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8090/api/schema/    # 401 since 2026-11-24 (signed-in users only)
docker logs --since 3m mediflow_celery | grep -E "ready|Connected"
docker logs --since 5m mediflow_backend | grep -oE '" [0-9]{3} ' | sort | uniq -c       # no 5xx
# saudapakka untouched:
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:3000    # 200
```
Notes: `/` returns 307 (redirect to login) — normal. `/api/v1/auth/login/` returns 405 on GET — normal (POST only).
`/api/schema/` triggers many harmless drf-spectacular "unable to guess serializer" warnings in the backend log — not real errors.

### Step 7 — Cleanup
Delete the temporary askpass/ssh helper scripts. Optionally record the deploy in the memory note.

---

## 4b. Extra pre-deploy checks for the access-control release (login + roles)

This release (see `docs/ACCESS_CONTROL.md`) removes login back doors and tightens API permissions. It cannot damage data,
but it **can lock the wrong person out** if production data is not what the code assumes. Do these read-only checks first,
on the server, and tell the user what they show before deploying:

```bash
docker exec mediflow_backend python manage.py shell -c "
from apps.accounts.models import Staff
from django.db.models import Count
print('active staff by role:', list(Staff.objects.filter(is_active=True).values_list('role').annotate(n=Count('id'))))
odd = Staff.objects.filter(is_active=True).exclude(role__in=['super_admin','admin','manager','billing_staff','view_only','cashier','custom'])
print('ACTIVE STAFF WITH AN UNKNOWN ROLE (would lose all access):', [(s.name, s.role) for s in odd])
print('active staff with an unusable password (could only ever log in via the old back doors):',
      [s.name for s in Staff.objects.filter(is_active=True) if not s.has_usable_password()])
"
```

- Any staff row with a role outside the five (`cashier` and `custom` are tolerated as `billing_staff`) gets **no** permissions: fix their role first.
- Rows stored as `custom` (written by the old staff form) or `cashier` keep working. List them with
  `docker exec mediflow_backend python manage.py normalize_staff_roles` and, if you want them tidied, rerun with `--apply`
  (flags are never touched; it only rewrites the role string).
- Staff listed as having an unusable password, or who currently log in with the word `password` / their own phone number,
  will be refused after this release: set a real password or PIN for them (Staff → edit) **before** deploying.
- No schema migration is involved, so rollback is the normal image/commit rollback in section 6.
- After deploying, log in with a normal account on the live site, and check `/api/v1/auth/me/` returns a `permissions` list.
- If the frontend and backend ever run different versions for a while, nothing breaks: an old frontend ignores the new
  fields, and a new frontend falls back to local rules when the server sends no `permissions`.

---

## 5. Things a future deploy should watch for

- **Data migrations run automatically on boot.** 2026-11-03: `core.0015_activate_pharma_tax_slabs` re-activated the 12% and 28%
  tax slabs on the live DB (reverse: `migrate core 0014`). Always read new migrations in Step 0 and tell the user about data-changing ones.
- Since 2026-11-24 the frontend is built in the image (Step 3) and a restart takes seconds. If the API address ever changes, change BOTH
  `apps/frontend/.env.local` and `build.args.NEXT_PUBLIC_API_URL` in the server compose, then rebuild. Backend restart is a few seconds.
- `requirements.txt` / Dockerfile changes are only applied by `docker compose build` (Step 3) — always build, don't just restart.
- Frontend `.env.local` and backend `.env` are baked in via bind mounts/env_file on the server; changing them needs `up -d` (recreate), not just restart.
- If incoming commits modify `docker-compose.yml`, `settings/base.py`, `nginx/nginx.conf` or add required env vars:
  stop, show the user, and merge by hand (keep the prod differences from §2).
- Git is the source of truth for code, but the server has 2 old stashes and untracked scripts — leave them.

---

## 6. Rollback

Set `B=/mediflow/backups/deploy_<TS>` and `TS=<TS>` from the deploy you want to undo.

**Code + containers only (no DB change needed):**
```bash
cd /mediflow
git reset --hard $(cat $B/git_head_before.txt)        # deliberate rollback — this is the one allowed hard reset
cp $B/docker-compose.yml docker-compose.yml           # restore prod compose (reset --hard reverts it to the git version!)
for i in backend frontend celery; do docker tag mediflow-$i:pre_deploy_$TS mediflow-$i:latest; done
docker compose up -d --no-deps --no-build backend celery frontend
docker restart mediflow_nginx
```
(Alternatively just `git checkout <old-sha>` equivalents + rebuild, but retagging the saved images is faster and exact.)

**Undo a migration without restoring the whole DB** (example for the 2026-11-03 one):
```bash
docker exec mediflow_backend python manage.py migrate core 0014
```

**Full database restore (destructive — confirm with the user first; this overwrites data created since the backup):**
```bash
docker stop mediflow_backend mediflow_celery
U=$(docker exec mediflow_postgres printenv POSTGRES_USER); D=$(docker exec mediflow_postgres printenv POSTGRES_DB)
docker exec -i mediflow_postgres pg_restore -U $U -d $D --clean --if-exists --no-owner < $B/db_$TS.dump
docker start mediflow_backend mediflow_celery
```
**Media restore** (only if media was damaged):
`docker run --rm -v mediflow_media_files:/m -v $B:/b alpine sh -c "cd /m && tar xzf /b/media_$TS.tar.gz"`

---

## 7. Deploy history

| Date | From → To | Backup dir | Notes |
|---|---|---|---|
| 2026-12-01 (2nd) | `83f2a80e` → `a407327e` | `/mediflow/backups/deploy_20261201_111055/` | Expiry Challan Phase 1 & 2 (additive migration `inventory.0035_expiry_challan`: `ExpiryChallan` & `ExpiryChallanItem` 1+ year archive, multi-bill return challans, Marg-style `GST INVOICE / CREDIT P.Return` print sheet, `Expiry History & Challans` tab); medicine search (`C,`/`C:` trigram fallback, outlet `MasterProductAlias`, Inventory page query parsing); billing Back/reload fix (`clear lastInvoice` on unmount, `router.replace` after edit); Add New Customer real `{detail}` error + removed duplicate `+ ADD NEW CUSTOMER` button; Billing Calculator (`Alt+K` + desktop/tablet/mobile buttons). `backend` + `celery` + `frontend` rebuilt in background while live traffic ran, swapped + nginx restarted. Verified: migration `inventory.0035_expiry_challan` OK, `/login` 200, `/api/v1/health/` 200, `saudapakka` 200, Next.js Ready in 743ms, celery ready. |
| 2026-12-01 | `b8fff3e1` → `567f5bfc` | `/mediflow/backups/deploy_20261201_090540/` | fix(billing): frontend-only zero-downtime-style swap (`frontend` rebuilt in background while old container served live billing, ~1.2 s container swap + nginx restart; `backend`, `celery`, `postgres`, `redis` untouched). `closeDraft()` now sends `DELETE /sales/drafts/{id}/` for server-backed drafts, and `useAutosaveDraft` aborts/cleans up if the draft was closed while the 2 s timer or `POST` was in-flight. Verified: `/login` 200, `/api/v1/health/` 200, `saudapakka` 200, Next.js Ready in 1181ms. |
| 2026-11-30 (6th) | `f61b5da2` → `b8fff3e1` | `/mediflow/backups/deploy_20261130_181815/` | fix(marg-import): two Sai Medical `daybook.xml` fixes in `books.py` + `books_update.py`: (1) `unique_no()` renumbers duplicate `SaleInvoice` / `SalesReturn` numbers (Sai Medical has two `A012635` bills on `2026-06-17`); (2) `sales_billed` check excludes `ROUND OFF` (`3,950.15`) and `write_books` accepts Dr on the bill's party ledger even when Marg put it under `INDIRECT INCOMES` (`A012359` for `337.00`). `backend` + `celery` rebuilt + recreated, nginx restarted; **no migration**. Full Sai Medical 3-file import dry-run (`execute(run, apply=False)`) passed `verify()` on all 50,057 vouchers. |
| 2026-11-30 (5th) | `8666d12f` → `f61b5da2` | `/mediflow/backups/deploy_20261130_175025/` | feat(marg-import): 1-click bulk action (`bulkNeeds`: `'keep'`, `'same_marg'`, `'add'`) for undecided rows in "Needs your choice" (look-alikes & uncertain new batches) so users don't have to click 160+ rows one by one before "Update stock" becomes clickable. Surfaced at the top of the "Needs your choice" tab and next to "Update stock" in the sticky footer. `backend` + `celery` + `frontend` rebuilt + recreated, nginx restarted; **no migration**. No config change: compose/env/base.py/nginx.conf byte-identical before/after. DB dump 98/98 tables, images tagged `pre_deploy_20261130_175025`. Verified: /login 200, health 200, /api/schema/ 401, saudapakka 200, frontend ready in 892ms, celery ready, no 5xx; `fix-live: BULK_NEEDS = ('keep', 'same_marg', 'add')` confirmed in running container. |
| 2026-11-30 (4th) | `99fa0f6c` → `8666d12f` | `/mediflow/backups/deploy_20261130_173442/` | fix(marg-import): stock report now read by **header name**, not column position. Sai Medical's export has 23 columns (no Barcode / sticker column); the old code required exactly 24 and failed with "Column 24 should be 'Barcode' but is ''". Required columns (Code, Product Name, Cost Price, M.R.P., …) are checked by name; Barcode, Supplier, Rack No., Inv.No are optional. Also: bills-update `mediflow_since` logic (skip Marg bills from days MediFlow has its own), `since` surfaced in choices endpoint, MAX_FILE_BYTES 200 MB → 600 MB. **backend + celery only** rebuilt + recreated, nginx restarted; **no migration**. No config change: compose/env/base.py/nginx.conf byte-identical before/after. DB dump 98/98 tables, media OK, images tagged `pre_deploy_20261130_173442`. Verified: /login 200, health 200, /api/schema/ 401, saudapakka 200, celery ready with inventory.marg_import, no 5xx; `fix-live: sticker optional = True` confirmed in running container. |
| 2026-11-30 (3rd) | `fb2d3042` → `99fa0f6c` | `/mediflow/backups/deploy_20261130_150646/` | Import from Marg -> **Update customers & products** (master file: adds new customers / suppliers / ledgers / products, asks about look-alikes and remembers "same one", details keep MediFlow's unless chosen, no balance changes) and **Update bills** (daybook: adds only what MediFlow lacks; look-alikes skipped by default, "skip / add all" for this import only; receipts matched against counter collections; only touched balances updated; GST filed-month warning only). backend/celery/frontend rebuilt + recreated, nginx restarted; **no migration**. No config change: compose/env/base.py/nginx.conf byte-identical before/after. DB dump 33 MB (98/98 tables), media 568 MB (gzip OK), images tagged `pre_deploy_20261130_150646`. Verified: /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready, no 5xx; both live outlets: replace LOCKED; 0 import runs. Undo is not built yet. |
| 2026-11-30 (2nd) | `989ab35b` → `fb2d3042` | `/mediflow/backups/deploy_20261130_141125/` | Settings -> Import from Marg -> **Update stock** (deletes nothing: compare Marg's stock report with an outlet in use, choose per batch, every change a stock-ledger row "Update from Marg", no GST write-off). backend/celery/frontend rebuilt + recreated, nginx restarted; one migration on boot: `inventory.0034_marg_import_update_mode` (widens `MargImportRun.mode` 8 -> 20 chars; column type only; undo with `migrate inventory 0033`). No config change: compose/env/base.py/nginx.conf byte-identical before/after. DB dump 33 MB (98/98 tables), media 568 MB (gzip OK), images tagged `pre_deploy_20261130_141125`. Verified: migration applied, /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready with `inventory.marg_import`, no 5xx; both live outlets: replace LOCKED, update available; 0 import runs. |
| 2026-11-30 | `e0172967` → `989ab35b` | `/mediflow/backups/deploy_20261130_125148/` | Settings -> Import from Marg (super admin only; permission `import_marg_data`): upload Marg's files (all three, or stock / daybook alone), a background check that is rolled back, preview MediFlow-now vs after-import, problem lists correctable on screen, choices where MediFlow and Marg differ, pack-size changes listed, then import with the outlet's name + password. backend/celery/frontend rebuilt + recreated, nginx restarted; one migration on boot: `inventory.0033_marg_import_run` (new table only, additive; undo with `migrate inventory 0032`). No config change: compose/env/base.py/nginx.conf byte-identical before/after. Pre-check: the worker consumes the default `celery` queue; the task sets its own limits (20 min soft / 21 hard) over the server's 240/300 s defaults; a full import takes ~1 min. DB dump 34 MB (97/97 tables), media 595 MB (gzip OK), images tagged `pre_deploy_20261130_125148`. Verified: migration applied, /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready with `inventory.marg_import`, no 5xx; only super admins get the permission; both live outlets report LOCKED (they hold data no import run wrote), 0 import runs. |
| 2026-11-28 (2nd) | `973dbb8` → `e017296` | `/mediflow/backups/deploy_20261128_133437/` | GST (`docs/GST.md`): returns include every document, one inter-state rule, books for returns / mixed-rate purchases / cess, 3B and 2B fixes, export permission, e-way / IRN use the outlet's own GSTIN, **input credit only for suppliers with a GSTIN** (`reports/itc.py`, non-blocking warning). backend/celery/frontend rebuilt + recreated (about 19 s to healthy), nginx restarted; one migration on boot: `reports.0011` (index only). All server configs byte-identical. Before: server tests 1145 passed (1 old failure `test_tax_slab_model_and_pos_validation`, 4 skipped), jest 1742 passed, every GST screen and download opened on the local stack. Pre-check on live data: no customer changes tax type; one supplier (Enzymed, GSTIN 33, state typed Maharashtra) becomes IGST. DB dump 31 MB (97/97 tables), media tar 568 MB (gzip OK), images tagged `pre_deploy_20261128_133437`. **After the swap** `sync_missing_snapshots` ran once (100 s, 0 failures; log in the backup dir): the report table was empty before, now 20515 sales, 418 sales returns, 3154 purchases, 1 debit note, one row per document. `rebuild_gst_snapshots` not run (nothing older to recalculate). Rollback: old images and code per §6; the index migration can stay. The backfilled report rows were built by the new code and the old screens were not tried against them. **Open:** GST screens not opened with a live login; e-invoice / e-way payloads unverified against the portal; no quotation save seen from the shop since the earlier deploy. |
| 2026-11-28 | `6103fc8` → `973dbb8` | `/mediflow/backups/deploy_20261128_125009/` | Quotation save and invoice printing. Live, three quotation saves had been refused (`extra_discount_pct` over 5 digits: a rupee bill discount); values are now rounded, the rupees saved, a retail line keeps its discounted rate, update takes the picked ledger. Printing: long bills split over sheets (they printed over the totals and lost lines), the popup no longer prints two copies, paper choice beside Print (A4 / half sheet wide or narrow edge first, per computer, default A4), time under the date, quotations name the shop and medicines. backend/celery/frontend rebuilt + recreated (about 23 s to healthy), nginx restarted; one migration on boot: `billing.0032_quotation_extra_discount_rupees` (adds one nullable column, additive; old code ignores it). No config change: all server configs byte-identical. Before: jest 1570 + 217 local-only passed, billing 227 passed (3 skipped), test bills printed to PDF in Chrome 156. **Not tested:** the shop's printer and its Chrome 109. DB dump 30 MB (97/97 tables), media tar 567 MB (gzip OK), images tagged `pre_deploy_20261128_125009`. Verified: migration applied, /login 200, health 200, /api/schema/ and quotations 401, public site 200, saudapakka 200, celery ready, no 5xx, no traceback, new code present. If only printing misbehaves, roll back the frontend image alone (the quotation fix is in the backend). **Open:** a saved quotation not yet confirmed from the shop (look for a 201 on `POST /api/v1/quotations/`); the older open items of 26 Nov about bills with small line discounts and the staff discount limit stand. |
| 2026-11-26 (2nd) | `fcdd652` → `6103fc8` | `/mediflow/backups/deploy_20261126_124330/` | Frontend only: the A4 invoice. Outlets that never saved printer settings carry the server's thermal default (`Batch` shown at width 0%), printed outside the frame; totals did not add up (value before GST beside a discount from MRP); CGST + SGST printed 1 paisa over the tax. Now `lib/printColumns.ts` + totals from the lines. Only `frontend` rebuilt/recreated + nginx restart; backend/celery/postgres untouched, no migrations, saved print settings not edited. Compose/env/base.py/nginx.conf byte-identical before/after. DB dump 30 MB (97/97 tables), frontend image tagged `pre_deploy_20261126_124330`; media tarball skipped (taken 28 min earlier in `deploy_20261126_121555`). Before: jest 1711 passed; page checked in a headless browser from a static render (not the print dialog). Verified: /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, no 5xx, new text in the built files. Open: the thermal slip still uses the saved columns and its own totals. |
| 2026-11-26 | `02dc239` → `fcdd652` | `/mediflow/backups/deploy_20261126_121555/` | Billing discounts. The server took a line discount off a second time (1% saved 98.01 for 99; bigger ones refused "Invalid Round Off" / false "Loss Sale Prevented"; in production since the 2026-11-03 deploy). Bill discount exact to the paisa; typed in rupees it stays that many rupees (also after modifying a saved bill); a cut discount now says asked / given on every layout; related screen and A4 print fixes. backend/celery/frontend rebuilt + recreated, nginx restarted; one migration on boot: `billing.0031_saleinvoice_extra_discount_rupees` (adds one nullable column, additive; old code ignores it, so an image rollback can leave it). No config change: compose/env/base.py/nginx.conf byte-identical before/after. Before: jest 1702 passed, billing + audit + inventory 755 passed (24 skipped); NOT clicked through in a real browser (counter PIN). DB dump 30 MB (97/97 tables), media tar 569 MB (gzip OK), images tagged `pre_deploy_20261126_121555`. Verified: migration applied, /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready, no 5xx, no traceback, new code present in backend and in the built frontend. **Open (owner deferred):** quotations keep only the percent bill discount, store a retail line at MRP, and may refuse a quotation with a rupee discount (many decimals). **Open (not checked, ask first):** bills saved 3-26 Nov with a small line discount may hold understated line totals / GST; the staff discount limit is not applied to the bill discount. |
| 2026-11-25 (4th) | `6e5a428` → `02dc239` | `/mediflow/backups/deploy_20261125_115516/` | Purchase entry accepts a wholly free line (Qty 0, Free 3): one rule `hasQuantity` on the screen and `check_line_quantities` on the server; plus the simpler shop form (frontend only). No migrations. backend/celery/frontend rebuilt, nginx restarted; server configs byte-identical before/after; saudapakka untouched. DB dump 31 MB (97 tables verified), media tar 597 MB. |
| 2026-11-25 (3rd) | `ce8af0b` → `6e5a428` | `/mediflow/backups/deploy_20261125_013225/` | Credit page synced the credit history of EVERY outlet when one had none (now only the outlet shown; opening balances on their own side); batch-wise report shows the assigned supplier; reloaded history batches carry a unit cost (Gross Profit no longer 100%); purchases Marg booked to its suspense ledger show their goods value. backend/celery rebuilt + recreated, nginx restarted; **no migration**; configs byte-identical; DB dump 97/97. Then `marg_import_books --apply` re-run for the reloaded outlet (show-only first; Marg-numbered documents only, none made at the counter; other outlets measured unchanged). Verified: /login, health, public site 200, no 5xx; Credit page and reports checked in a rolled-back transaction; the other outlet unchanged. |
| 2026-11-25 (2nd) | `9c57678` → `ce8af0b` | `/mediflow/backups/deploy_20261125_011552/` | Customers list/page sent no bill count ("Total bills" 0 for everyone); also the shop form for the Marg reload. backend/celery rebuilt + recreated, nginx restarted; **no migration**; configs byte-identical; DB dump 97/97. Verified: /login, health, public site, saudapakka 200. |
| 2026-11-25 | `45dff93` → `532cde1` | `/mediflow/backups/deploy_20261125_004511/` | Outlet reload from Marg (owner's decision): new commands only (`marg_import_stock`, `marg_import_parties`, `marg_import_books`, `apps/inventory/marg_import/`). backend/celery rebuilt + recreated, nginx restarted; **no migration**, frontend untouched. No config change: compose/env/base.py/nginx.conf byte-identical before/after. DB dump 97/97 tables, images tagged `pre_deploy_20261125_004511`; media not affected. The Marg files are in `/mediflow/import_data/` on the server (not in git). Ran inside `mediflow_backend`: Phase 1 show-only (identical to the local rehearsal), then Phases 1-3 with `--apply --confirm <outlet name>`; each phase checked itself in its transaction and measured the other outlets before/after (unchanged). An independent record-by-record comparison of the live data with the Marg files matched except the known shop lists. Verified: /login 200, health 200, public site 200, saudapakka 200, no 5xx, the other outlet's bills unchanged. To redo: the commands are repeatable from the files; a full DB restore would also remove the other outlet's later bills, so ask first. |
| 2026-11-24 (6th) | `734510f` → `97bc778` | `/mediflow/backups/deploy_20261124_124741/` | Landing cost and cost floor. A bill was refused with "Security Block: Invalid Round Off (₹-13.98)": purchases stored the landing cost on the purchase line only, so the batch had none and the server held the sale to the PTR while the screen used the purchase rate. Now `purchases/landing.py` (one rule) writes `Batch.landing_rate` on every purchase save / edit; `cost_floor_per_pack` is the one floor rule (retail: landing cost, else purchase rate, PTR last) and is sent to the screen with every batch (`retailCostFloor` / `wholesaleCostFloor`); a discount below cost answers `DISCOUNT_BELOW_COST` in plain words. backend/celery/frontend rebuilt + recreated, nginx restarted; **no migration**. No config change: compose/env/base.py/nginx.conf byte-identical before/after. DB dump 29 MB (97/97 tables), media 609 MB (gzip OK), images tagged `pre_deploy_20261124_124741`. Verified: /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready, no 5xx; on the five batches of the refused bill every line is at or above its minimum (BUDECORT 4 x 14.62 = 58.48, the bill has 63.68), so it is accepted as the screen sends it. **Data step, run the same day with the owner's OK:** `manage.py fill_batch_landing_cost --apply` filled `Batch.landing_rate` on the 1,001 stocked batches that had none (980 from their purchase line, 21 from their purchase rate; all + GST: Manavta Pharma's "landing cost includes GST" was switched on by a staff member at 18:23, between the dry run and the apply, so its 9 batches include GST too). Now 8,019 of 8,019 stocked batches have a landing cost. Before it: a fresh DB dump and the list of rows with their old values in `/mediflow/backups/landing_fill_20261124_125423/` (`batches_before.csv`; to undo, set `landing_rate` back to NULL for those ids). Found afterwards: 24 of the filled batches have a landing cost above their MRP and cannot be billed at MRP (17 were already so before, 7 are new because GST is now counted: cost entered equal to or above MRP); they need their cost or MRP corrected. |
| 2026-11-24 (5th) | `d2bff94` → `734510f` | `/mediflow/backups/deploy_20261124_111542/` | GST rates no longer block anything: a product is sold and edited at the rate it carries (`TaxSlab` is a list, the only check is a number 0-100); "Type" is an editable field; Edit Product shows / offers 40% and the product's own rate; the inventory list's quick edit also offers Salt, Maker and Type. backend/celery/frontend rebuilt + recreated, nginx restarted; one migration on boot: `core.0017_taxslab_40_percent` (data: adds the 40% row to `core_taxslab`; two wording-only AlterFields; undo with `migrate core 0016`). No config change: compose/env/base.py/nginx.conf byte-identical before/after. Pre-check (read-only): slab rows 0/5/12/18/28 all active; exactly ONE product was blocked, ENERZAL ZERO ORANGE (40%, HSN 2202, in stock at SAI Medical); 13 products have a blank type (handled: a blank type is "none chosen", second commit `734510f`). DB dump 29 MB (97/97 tables), media 610 MB (gzip OK), images tagged `pre_deploy_20261124_111542`. Verified: migration applied, /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready, no 5xx; inside the live container in a rolled-back transaction: editing Enerzal (salt + type, rate 40) 200, and a bill for Enerzal gets past the GST check (refused only for the deliberately excessive quantity), nothing left changed. Known gap: the ERP sales book has slab columns for 5/12/18/28 only, so 40% tax shows in Total GST but in no slab column. |
| 2026-11-24 (4th) | `dc1a2d1` → `d2bff94` | `/mediflow/backups/deploy_20261124_095959/` | Edit the customer from the billing screen (Edit beside Change, ⋮ menu, phone customer sheet; `EditBillCustomer`, `lib/billCustomer.ts`) and the fixes that make customer edits actually save: `customersApi` sends every field, `PUT /customers/<id>/` keeps the ledger's name / mobile / address / GSTIN in step (`sync_customer_ledger`), a number is checked only when it changes, the address no longer gains the state on every save. backend/celery/frontend rebuilt + recreated, nginx restarted; **no migration**. No config change: compose/env/base.py/nginx.conf byte-identical before/after. Tested on a local copy by the owner before deploying. Pre-check (read-only): 4,424 active customers, 32 with a number that is not a 10-digit mobile (uneditable before; 1 `TMP-`, 31 imported); 298 customer ledgers (17 named "Name (mobile)", 281 plain "Name", 0 out of step with their customer, so nothing to repair). DB dump 29 MB (97/97 tables), media 610 MB (gzip OK), images tagged `pre_deploy_20261124_095959`. Verified: /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready, no 5xx; the edit path was exercised inside the live container in a rolled-back transaction (edit with ledger rename 200, non-mobile number customer 200, bad new number 400, state + licence fields saved, nothing left changed). |
| 2026-11-24 (3rd) | `34da0dd` → `dc1a2d1` | `/mediflow/backups/deploy_20261124_092217/` | Fast, safer counter PIN (`apps/accounts/pins.py`, new `Staff.pin_lookup` receipt, PIN screen without the fixed pause, `/inventory/adjust/` PIN guesses now limited). backend/celery/frontend rebuilt + recreated, nginx restarted; one migration on boot: `accounts.0031_staff_pin_lookup` (adds one column with a database-level default, additive; undo with `migrate accounts 0030`). No config change: compose/env/base.py/nginx.conf byte-identical before/after. Pre-check: 11 active staff (7 + 4), all with pbkdf2 PIN hashes, none empty; one slow hash check is ~185 ms on this server, so the old lookup cost ~0.9 s for the 7-person outlet plus the 0.5 s pause. DB dump 29 MB (97/97 tables), media 607 MB (gzip OK), images tagged `pre_deploy_20261124_092217`. Verified: migration applied, /login 200, health 200, /api/schema/ 401, public site 200, saudapakka 200, celery ready, no 5xx; receipt logic checked inside the live container (190 ms first check, 0.04 ms with a receipt, old PIN refused after a PIN change). Each person's first PIN entry after this deploy is still slow once: their receipt is written then. |
| 2026-11-24 (2nd) | `e55cf84` → `34da0dd` | `/mediflow/backups/deploy_20261124_083416/` | `/admin/` for super admins only: nginx IP allow-list `182.70.63.4` removed (not the shop's address, confirmed by the owner), `/admin/login/` rate limited (login zone), Django `admin.site.has_permission` = active `super_admin` only (live check: only Hira Lal can open it, the other 10 active staff cannot). Only `backend` rebuilt/recreated + nginx recreated; no migrations. Compose/env/base.py byte-identical before/after; nginx.conf changed through git (intended). DB dump 97/97 tables. Verified: /login 200, health 200, /admin/ 302 to login, public site 200, saudapakka 200. |
| 2026-11-24 | `dd22708` → `f3e2c73` | `/mediflow/backups/deploy_20261124_080554/` | Performance phases 1-4 + leftovers (search indexes, bill save, frontend redraws, Accounts Dashboard fixed, dead audit card removed, WeasyPrint libs: PDF export was broken). **Server config changed on purpose (user-approved Phase 4)**: `docker-compose.yml` edited by hand: postgres `shared_buffers=1GB effective_cache_size=4GB work_mem=16MB maintenance_work_mem=256MB random_page_cost=1.1` + `shm_size 256mb`; redis `--maxmemory 256mb --maxmemory-policy volatile-lru`; gunicorn `gthread --threads 4 --max-requests 1000 --max-requests-jitter 100 --worker-tmp-dir /dev/shm`; frontend `build.args.NEXT_PUBLIC_API_URL` + command `npm start` (no rebuild at start); celery `--max-tasks-per-child=50`; json-file log rotation 20m x5 on all 6 services. `nginx/nginx.conf` changed through git (server copy was identical to git): real client IP from `X-Real-IP` (trusted from 172.16.0.0/12), upstream keepalive, `/_next/static` proxy cache, `worker_processes auto`. 2 migrations on boot, both index-only and CONCURRENT: `inventory.0031` (UPPER trigram on products), `inventory.0032` (stock ledger outlet/date). All 6 MediFlow containers recreated (postgres/redis first, healthy in 11 s; total switch-over ~55 s). DB dump 29 MB (97/97 tables), media 575 MB, images tagged `pre_deploy_20261124_080554`. Verified: /login 200, /api/v1/health/ 200, /api/schema/ 401 (now signed-in only), public site 200, saudapakka 200, nginx sees real client IPs, `_next/static` cache HIT, cache on Redis db 1, Celery limits 240/300 s loaded, search uses `master_prod_uname_trgm_gin`, no 5xx. To roll back the compose change: `cp $B/docker-compose.yml docker-compose.yml` then `up -d` the services. |
| 2026-11-15 | `62c4a12` → `4bf5102` | `/mediflow/backups/deploy_20261114_192517/` | Backend-only fix: scans failed with "value too long for type character varying(20)" (Gemini returns every phone number on the bill; `ocr_distributor_phone` is 20 chars) — `tasks.fit_to_columns` now fits OCR text to column lengths (phone keeps whole numbers). Found in `mediflow_celery` logs. Only `backend` + `celery` rebuilt/recreated + nginx restart; frontend/postgres/redis untouched, no migrations. Backup: DB dump 27 MB (95/95 tables verified), media tar 552 MB (gzip OK), configs, images tagged `pre_deploy_20261114_192517`. Server config files byte-identical before/after; saudapakka untouched (3000 → 200). Verified: /login 200, /api/schema/ 200, public site 200, celery ready, fix present in worker. |
| 2026-11-18 | `4bf5102` → `dd22708` | `/mediflow/backups/deploy_20261118_071837/` | Audit trail v3 (`/admin/audit`, super admin only, append-only table, 365-day retention), Expiry Manager, stock ledger redesign + batch supplier, invoice previews, purchase invoice A4 preview. backend/celery/frontend rebuilt + nginx restart; 3 migrations on boot, all additive: `audit.0008_audit_trail_v3`, `audit.0009_append_only` (Postgres trigger), `inventory.0030_batch_supplier`. `settings/base.py` left untouched (the old `audit` queue route stays but nothing uses it). Production had 0 old audit-log rows, so nothing to backfill or purge. DB dump 28 MB (95 tables verified), media tar 563 MB. Server config files byte-identical before/after; saudapakka untouched. |
| 2026-11-14 (4th) | `19fcf07` → `62c4a12` | `/mediflow/backups/deploy_20261114_094130/` | Frontend-only: fixes the white screen after saving a bill and tapping New bill on the phone (`app/billing/page.tsx` keeps one bill on screen). Only `frontend` rebuilt/recreated + nginx restart; backend/celery/postgres untouched, no migrations. DB dump 27 MB (95 tables verified), configs and old frontend image tagged (`60a91fc1eee3`; new `90034f996524`). Server config files byte-identical before/after; saudapakka untouched. |
| 2026-11-14 (3rd) | `44c9373` → `19fcf07` | `/mediflow/backups/deploy_20261114_092058/` | Frontend-only: installed web app no longer locks to landscape (`public/manifest.json` `orientation: "any"`, the conflicting `app/manifest.ts` removed). Only `frontend` rebuilt/recreated (~60 s to ready) + nginx restart; backend/celery/postgres untouched, no migrations. DB dump 27 MB (95 tables verified), configs and old frontend image tagged. Server config files byte-identical before/after; saudapakka untouched. Live check: `/manifest.json` says `any`, `/manifest.webmanifest` is 404, one manifest link on the page. Phones that already installed the app keep the old setting until it is removed and installed again. |
| 2026-11-14 (2nd) | `e65de06` → `44c9373` | `/mediflow/backups/deploy_20261114_090159/` | Frontend-only: phone navigation (accordion menu, Find a page, section chips; Back closes the menu; fixes the billing-screen menu that could not navigate) and the scanned-bill "name the unmatched lines" message. Only `frontend` rebuilt/recreated (build ok, ~75 s to ready) + nginx restart; backend/celery/postgres untouched, no migrations. Backup: DB dump 27 MB (95 tables verified) + configs + old frontend image tag; media tarball skipped. Server config files byte-identical before/after; saudapakka untouched. One SSH attempt (`NumberOfPasswordPrompts=1`), no lockout. |
| 2026-11-14 | `d83c0e4` → `e65de06` | `/mediflow/backups/deploy_20261113_204710/` | Phone billing + phone New Purchase layouts, medicine search syntax, catalogue suggestions (Composition / Manufacturer), PKG safety rules, login form posts (never GET), plus the merged `fix/scan-review-save` (scanned-bill save, row check, orientation, training samples). backend/celery/frontend rebuilt + nginx restart; one migration on boot: `purchases.0022_scantrainingsample` (creates a table, additive). Server config files byte-identical before/after; saudapakka untouched. DB dump 27 MB (94 tables verified), media tar 552 MB. Note: the dev test login (7972127935) does not exist in production. A first SSH attempt with a wrong password got the dev IP banned by fail2ban: use `-o NumberOfPasswordPrompts=1` and make only ONE attempt. |
| 2026-11-12 | `d065f12` → `d83c0e4` | `/mediflow/backups/deploy_20261112_195318/` | Family accounts, PO lifecycle, server-side access control, OCR overhaul, mobile-responsive frontend, bill-edit date fix. backend/celery/frontend rebuilt + nginx restart; 14 migrations applied on boot (accounts 0028-0030, billing 0028-0030, core 0016, inventory 0029, purchases 0016-0021), none destructive. Pre-deploy staff check clean (11 active staff, no unknown roles, no unusable passwords). Server config files untouched. DB dump 28 MB, media tar 650 MB. |
| 2026-11-03 (2nd) | `ca2d047` → `d065f12` | `/mediflow/backups/deploy_20261103_173854/` | Frontend-only: purchase product-search dropdown (4 visible + scroll) and arrow-key duplicate-row fix. Only `frontend` rebuilt/recreated (1m12s build, ~45s start) + nginx restart; backend/celery untouched, media tarball skipped (not affected). |
| 2026-11-03 | `763de0d9` → `ca2d047` | `/mediflow/backups/deploy_20261103_142602/` | ERP reports, purchases/OCR, billing integrity, tax-slab migration `core.0015`; OpenCV pinned `5.0.0.93`. Build 3m45s. All checks passed; saudapakka unaffected. |
| 2026-10-25 and earlier | → `763de0d9` | `/mediflow/backups/pre_deploy_*.dump`, `docker-compose.yml.*.bak` | Earlier manual deploys (dump + compose `.bak` per deploy). |

Older server-side backups also live in `/mediflow/backups/` (`mediflow_db*.dump`, `mediflow_media*.tar.gz`, `pre_*` dumps). Prune only with the user's OK.
