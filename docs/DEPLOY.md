# Deploy on your Fedora home lab (Phases 5–6)

Goal: open the app on your phone over Tailscale, and have it refresh itself on the 1st of each month. Cost: $0.

```
phone ──Tailscale (encrypted)──▶ Fedora box
                                  └─ Caddy  (listens ONLY on the Tailscale IP, port 80)
                                       └─ app container (FastAPI, not reachable directly)
                                            ├─ data/   ← bind mount: your git repo's CSVs
                                            └─ var/    ← volume: hrinfra.db + downloaded PDFs
systemd timer (1st of month) ─▶ docker compose run --rm app python3 monthly.py
```

## 1. Install the tools (once)

Fedora ships Podman by default. This guide uses Docker, as the plan says:

```bash
sudo dnf install moby-engine docker-compose
```
```bash
sudo systemctl enable --now docker
```
```bash
sudo usermod -aG docker $USER
```

Log out and back in so the `docker` group applies. Check with `docker run --rm hello-world` and `docker compose version`. If `docker compose` (with a space) isn't found, follow Docker's own Fedora install page instead; everything below works the same.

Tailscale (if it's not on the box yet):

```bash
sudo dnf install tailscale
```
```bash
sudo systemctl enable --now tailscaled
```
```bash
sudo tailscale up
```

## 2. Get the code onto the box

```bash
mkdir -p ~/projects/active && cd ~/projects/active
```
Then clone your GitHub repo (or unzip the project) into `hr-infra-tracker`.

## 3. Point it at your Tailscale address

```bash
cd ~/projects/active/hr-infra-tracker
```
```bash
cp .env.example .env
```
```bash
tailscale ip -4
```
Put that address in `.env` as `TAILSCALE_IP=100.x.y.z`.

## 4. Start it

```bash
docker compose up -d --build
```

Check it:

```bash
docker compose ps
```
```bash
docker compose logs app
```

Then on your phone, with Tailscale on, open `http://100.x.y.z`.

**If the page doesn't load:**

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `cannot assign requested address` on start | Tailscale wasn't up when Docker started | `sudo tailscale up`, then `docker compose up -d` |
| App logs say `Permission denied` on `data/` | SELinux label, or folder not owned by uid 1000 | Keep the `:Z` in compose.yaml; `sudo chown -R 1000:1000 data` |
| Works on the box, not the phone | Phone's Tailscale is off, or wrong IP | `tailscale status` on both |
| `unhealthy` in `docker compose ps` | API not answering | `docker compose logs app` |

## 5. Turn on the monthly refresh

The timer runs as your user, so it needs your `docker` group, and "linger" so it runs while you're logged out.

```bash
mkdir -p ~/.config/systemd/user
```
```bash
cp deploy/systemd/hr-infra-monthly.* ~/.config/systemd/user/
```

Open `~/.config/systemd/user/hr-infra-monthly.service` and check that `WorkingDirectory=` matches where the repo lives. Then:

```bash
systemctl --user daemon-reload
```
```bash
systemctl --user enable --now hr-infra-monthly.timer
```
```bash
sudo loginctl enable-linger $USER
```

Check when it fires next:

```bash
systemctl --user list-timers
```

Run it right now, and read its log:

```bash
systemctl --user start hr-infra-monthly.service
```
```bash
journalctl --user -u hr-infra-monthly.service -n 30
```

## 6. Each month: queue the new report

HRTAC's report links have unpredictable IDs, so the job can't guess them. When a new report is posted, add one line to `data/report_queue.csv`:

```
as_of,url
2026-12,https://www.hrpdcva.gov/DocumentCenter/View/NNNNN/...
```

Before trusting the first real run, do a dry run:

```bash
docker compose run --rm app python3 monthly.py --dry-run
```

If it says **"Scraped 0 known projects"**, the real PDF's column headers differ from the fake sample. Open the PDF, compare its header words with `COLUMN_KEYWORDS` in `scrape_hrtac.py`, and adjust them. If it lists project names **"not in data/hrtac_names.csv"**, add those names to that file.

After a real run, the changed CSVs are in your repo. Review and commit them:

```bash
git diff data/
```

## 7. Updating the app after code changes

```bash
git pull
```
```bash
docker compose up -d --build
```

## HTTPS on your tailnet (optional)

Plain HTTP is fine inside Tailscale (it's already encrypted end to end). If you want a real `https://yourbox.tailnet-name.ts.net` address, turn on HTTPS certificates in the Tailscale admin console (DNS page), then run `tailscale serve --bg http://100.x.y.z:80` on the box (your Tailscale IP, because Caddy listens only there, not on localhost). Tailscale handles the certificate; Caddy stays as it is.
