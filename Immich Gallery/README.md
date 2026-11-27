# Immich Gallery

Self-hosted photo gallery using [Immich](https://immich.app) and Docker.

## Setup

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/).
2. Edit `.env` (see variables below).
3. Start the stack:

```bash
docker compose up -d
```

Open **http://localhost:2283** and create the admin account.

Stop:

```bash
docker compose down
```

## `.env` variables to change

| Variable | Purpose |
| --- | --- |
| `UPLOAD_LOCATION` | Where Immich stores uploads (default `./library`). Point this at an SSD if you want. |
| `DB_DATA_LOCATION` | Postgres data directory (default `./postgres`). |
| `DB_PASSWORD` | Database password. Set a strong unique value. |
| `EXTERNAL_PHOTOS_PATH` | Absolute path to an existing photo folder mounted read-only at `/mnt/external_photos`. |

`DB_USERNAME` and `DB_DATABASE_NAME` can stay as `postgres` / `immich` unless you have a reason to change them.

After changing `EXTERNAL_PHOTOS_PATH`, restart with `docker compose up -d`, then in Immich: **Administration → External Libraries** and add `/mnt/external_photos`.
