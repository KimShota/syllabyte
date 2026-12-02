#!/bin/zsh
# Brings up a pilot session on this laptop and opens the QR page: server, workers, Metro (proxying the server) and a
# single-use sign-in link. Safe to run again: what is already running is left alone, and a new link is made.
#   apps/server/scripts/pilot-start.sh <name> <email>      data in apps/server/data/<name>, logs in runs/<name>
set -u
NAME=${1:?name}; EMAIL=${2:?email}
PORT=8796
cd "${0:A:h}/../../.." || exit 1
# one session, one name: a finished participant's data is never opened again. Their names are kept out of git, one
# pattern a line (e.g. iva*), in apps/server/data/closed-sessions: add a participant's there once their session is over.
CLOSED=(pilot '*rehearsal*' '*backup*' pilot-linktest 'demo*')
[ -s apps/server/data/closed-sessions ] && CLOSED+=(${(f)"$(<apps/server/data/closed-sessions)"})
for P in $CLOSED; do
  [[ $NAME == ${~P} ]] && { echo "$NAME holds an earlier session's data; choose a new name."; exit 1; }
done
ROOT=$PWD; LOG=$ROOT/runs/$NAME; DATA=data/$NAME
export PATH=/opt/homebrew/bin:$HOME/.local/bin:$PATH
command -v node >/dev/null || { [ -s "$HOME/.nvm/nvm.sh" ] && . "$HOME/.nvm/nvm.sh"; }
mkdir -p "$LOG" "apps/server/$DATA"
IP=$(ipconfig getifaddr en0 || ipconfig getifaddr en1) || { echo "No network: connect to Wi-Fi first."; exit 1; }
up() { lsof -tiTCP:$1 -sTCP:LISTEN >/dev/null; }
W="ingestion_agent.worker --server http://localhost:$PORT"

# An earlier participant's server and workers are stopped (their data stays as it is): left running, they would take
# this participant's answers into the earlier database.
if up $PORT; then
  OLD=$(lsof -p $(lsof -tiTCP:$PORT -sTCP:LISTEN) 2>/dev/null | awk '/syllabyte\.db$/{print $NF; exit}')
  if [ "$OLD" != "$ROOT/apps/server/$DATA/syllabyte.db" ]; then
    echo "Stopping the server on ${OLD:-an unknown database}"
    pkill -f "$W"; kill $(lsof -tiTCP:$PORT -sTCP:LISTEN)
    up 8081 && kill $(lsof -tiTCP:8081 -sTCP:LISTEN)  # Metro too: it logs to the earlier session's folder
    for i in {1..20}; do up $PORT || { pgrep -f "$W" >/dev/null || break; }; sleep 1; done
    { up $PORT || pgrep -f "$W" >/dev/null; } && { echo "NOT READY: the earlier session's server or workers didn't stop."; exit 1; }
  fi
fi
pgrep -fl "$W" | grep -v -- "--work-dir runs/$NAME/" >/dev/null && pkill -f "$W" && sleep 3  # workers of another session

pgrep -f "caffeinate -ims -t 259200" >/dev/null || (nohup caffeinate -ims -t 259200 >/dev/null 2>&1 &)  # stay awake 3 days (lid open)

cd "$ROOT/apps/server"
SYLLABYTE_DB=$DATA/syllabyte.db npm run -s allowlist -- add "$EMAIL" student
if ! up $PORT; then
  (RESEND_API_KEY= SYLLABYTE_DB=$DATA/syllabyte.db SYLLABYTE_FILES=$DATA/files PORT=$PORT nohup npm run -s start >>"$LOG/server.log" 2>&1 &)
fi
cd "$ROOT"
export SYLLABYTE_WORKER_TOKEN=$(grep ^SYLLABYTE_WORKER_TOKEN apps/server/.env | cut -d= -f2-) ANTHROPIC_KEY_NAME=ANTHROPIC_API_KEY
pgrep -f "$W --kinds syllabus" >/dev/null || (nohup uv run python -u -m ingestion_agent.worker --server http://localhost:$PORT --kinds syllabus,deck_read,placement,deck,question,link_pass,preview,question_bank --work-dir "runs/$NAME/work" --budget-usd 15 >>"$LOG/worker.log" 2>&1 &)
# A cap on this participant's videos, kept in runs/<name>/max-videos (e.g. `echo 3 > runs/<name>/max-videos`): videos
# already started count against it, so running this again never makes more than the cap.
VARGS=(); START_VIDEOS=1
if [ -s "$LOG/max-videos" ]; then
  STARTED=$(sqlite3 -readonly "apps/server/$DATA/syllabyte.db" "select count(*) from jobs where kind='video' and status!='queued'" 2>/dev/null || echo 0)
  LEFT=$(( $(cat "$LOG/max-videos") - STARTED ))
  if [ $LEFT -gt 0 ]; then VARGS=(--max-jobs $LEFT); else START_VIDEOS=0; echo "Video cap reached: no video worker started."; fi
fi
[ $START_VIDEOS = 1 ] && { pgrep -f "$W --kinds video" >/dev/null || (nohup uv run python -u -m ingestion_agent.worker --server http://localhost:$PORT --kinds video --work-dir "runs/$NAME/video-work" --budget-usd 8 "${VARGS[@]}" >>"$LOG/video-worker.log" 2>&1 &); }
ENVFILE=apps/mobile/.env.local
WANT="EXPO_PUBLIC_API_BASE=http://$IP:8081"
if [ "$(cat $ENVFILE 2>/dev/null)" != "$WANT" ]; then  # a new network: the app must be told the new address
  echo "$WANT" >$ENVFILE
  up 8081 && kill $(lsof -tiTCP:8081 -sTCP:LISTEN) && sleep 2
fi
if ! up 8081; then
  (cd apps/mobile && SYLLABYTE_API_PROXY=http://127.0.0.1:$PORT CI=1 nohup npx expo start --port 8081 --clear >>"$LOG/metro.log" 2>&1 &)
fi
for i in {1..60}; do curl -sf -m 3 "http://$IP:8081/api/health" >/dev/null && break; sleep 1; done
curl -sf -m 5 "http://$IP:8081/api/health" >/dev/null || { echo "NOT READY: the server can't be reached through Metro (see $LOG)"; exit 1; }
# bundle now, so the first scan doesn't wait for it
BUNDLE=$(curl -s -m 60 -H "expo-platform: ios" -H "accept: application/expo+json" "http://$IP:8081/" | python3 -c "import json,sys; print(json.load(sys.stdin)['launchAsset']['url'])")
curl -sf -m 240 -o /dev/null "$BUNDLE" || { echo "NOT READY: the app didn't bundle (see $LOG/metro.log)"; exit 1; }
cd apps/server
LINK=$(SYLLABYTE_DB=$DATA/syllabyte.db npm run -s pilot-link -- "$EMAIL" "$IP" 72)
cd "$ROOT"
uv run -q --with segno python apps/server/scripts/pilot_qr.py "$LINK" "$LOG/qr.html" >/dev/null
echo "READY: $EMAIL on http://$IP:8081 (server $PORT, data apps/server/$DATA). QR: $LOG/qr.html"
[ "${OPEN:-1}" = 1 ] && open "$LOG/qr.html"
exit 0
