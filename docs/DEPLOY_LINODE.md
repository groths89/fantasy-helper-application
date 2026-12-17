# Moving from Lightsail to Linode

The app moves to **https://fantasy-helper.gregorypaulrothstein.dev**. The old site at `gregsfantasyhelper.solutions` stays up on Lightsail until you shut it down in the last step.

## 1. Save anything you customised

The old setup stored uploaded projections and scoring inside the container. On Lightsail:

```bash
docker cp fantasy_helper_app_api:/app/app/data ./fantasy-data
```

Download `hitter_projections.csv`, `pitcher_projections.csv` and `scoring_settings.json` from there.

## 2. Create the server

In Linode, create a **Nanode 1 GB** with **Ubuntu 24.04** and add an SSH public key. Use a key made for this, because GitHub will hold the private half:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/fantasy_linode -N ''
```

Then, from this repository:

```bash
ssh -i ~/.ssh/fantasy_linode root@LINODE_IP 'bash -s' < deploy/linode-setup.sh
```

## 3. Add the settings

Copy `.env.example` to a new file, fill it in, and upload it:

```bash
scp -i ~/.ssh/fantasy_linode linode.env deploy@LINODE_IP:fantasy-helper/.env
ssh -i ~/.ssh/fantasy_linode deploy@LINODE_IP 'chmod 600 fantasy-helper/.env'
```

If you reuse the `.env` from Lightsail, delete its `YAHOO_REDIRECT_URI` line and update `FRONTEND_URL`.

Upload the files from step 1 into `fantasy-helper/state/` the same way. The API will not start without `SECRET_KEY`.

## 4. Add the subdomains

In the Cloudflare dashboard, open `gregorypaulrothstein.dev` > DNS > Records and add:

| Type | Name | IPv4 address | Proxy status |
|---|---|---|---|
| A | `fantasy-helper` | the Linode IP | **DNS only** (grey cloud) |
| A | `ntfy` | the Linode IP | **DNS only** (grey cloud) |

Use DNS only so that Caddy can get and renew the HTTPS certificate itself. Your existing records, and the site on the main domain, are not affected.

Then in your [Yahoo developer app](https://developer.yahoo.com/apps/), set the redirect URI to exactly:

```
https://fantasy-helper.gregorypaulrothstein.dev/auth/yahoo/callback
```

If Yahoo allows only one, signing in on the old site stops working from that point.

## 5. Deploy

In GitHub, under Settings > Secrets and variables > Actions:

| Kind | Name | Value |
|---|---|---|
| Secret | `LINODE_IP` | the server's IP |
| Secret | `LINODE_SSH_KEY` | contents of `~/.ssh/fantasy_linode` |
| Variable | `DEPLOY_ENABLED` | `true` |

Push to `main`, or run the workflow by hand from the Actions tab.

## 6. Set up phone alerts

The deploy also starts a private [ntfy](https://ntfy.sh) server. Create your login on it:

```bash
ssh -i ~/.ssh/fantasy_linode deploy@LINODE_IP
cd ~/fantasy-helper
docker compose exec ntfy ntfy user add me          # asks for a password
docker compose exec ntfy ntfy access me lineup rw
docker compose exec ntfy ntfy token add me         # prints a token starting tk_
```

Put the token in `.env` as `NTFY_TOKEN=tk_...`, check that `NTFY_URL=http://ntfy/lineup` is there too, then apply it:

```bash
nano .env
docker compose up -d backend
```

On your phone, install the ntfy app and, in its settings:

1. Set the default server to `https://ntfy.gregorypaulrothstein.dev` (exactly, with no slash at the end).
2. Add a user for that server: `me` and the password you chose.
3. Subscribe to the topic `lineup`, and allow notifications.

## 7. Check it, then shut down Lightsail

1. Open https://fantasy-helper.gregorypaulrothstein.dev and sign in with Yahoo straight away: the first Yahoo account to sign in becomes the owner, and all others are refused.
2. Check the Planner, then send a test alert from Settings.
3. After a few days without trouble, delete the Lightsail instance **and its static IP** (an unattached static IP is billed), along with any snapshots. Check first that nothing else runs there.
4. Remove the old DNS records for `gregsfantasyhelper.solutions`, so they do not point at an IP you no longer own.

## If something goes wrong

```bash
cd ~/fantasy-helper
docker compose logs --tail 100 backend
docker compose logs --tail 100 caddy
docker compose logs --tail 100 ntfy
```

To hand the app to a different Yahoo account, delete `state/owner.json` and `state/token.json`.
