# Exposure, stage 1

Standard-library Python 3.12 service; no dependencies, no build-time downloads beyond the
base image.

## Build and start

```
docker build -t exposure-stage1 .
docker run --rm -e PORT=8080 -p 8080:8080 -v exposure-data:/data exposure-stage1
```

`GET http://localhost:8080/health` returns 200 once ready (well under a second).
Without `-v`, state still survives `docker restart` / `docker kill` + `docker start` of the
same container because `/data` is a declared volume.

## Without Docker

```
PORT=8080 DATA_DIR=./data python3 -m app.main
```

## Durability

Every state-changing response is sent only after its record has been appended (one `write`
call) to `/data/wal.jsonl`; on start the log is replayed, a torn last line (never answered) is
dropped. The log is the state, so kill -9 loses nothing that was answered. Records are also fsynced (group commit) before the response is sent; set `FSYNC=0` to
turn that off.

## Tests

```
python3 -m unittest discover -s tests -v
```

## Stage 2

Same build and start command as stage 1 (`docker build` on the `Dockerfile`, then run with
`-e PORT=<port>`). Stage 2 adds ecosystems (plain, wren, heron, crane), yanks (`POST /yanks`),
freezes (`POST /freezes`), the ops dashboard (`GET /dashboard`), export version 2, and import of
version 1 and 2 documents. The dashboard page is served by the service and loads nothing from any
other host.

Tests (standard library only):

```
python3 -m unittest discover -s tests -p 'test_*.py' -v
```
