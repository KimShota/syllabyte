#!/usr/bin/env bash
# The worker's ElevenLabs voices (animation_agent/tts.py ElevenLabsBackend). Run from the laptop:
#   deploy/worker/elevenlabs.sh root@<worker-ip> key   paste the ElevenLabs API key at a hidden prompt
#   deploy/worker/elevenlabs.sh root@<worker-ip> on    new videos speak with ElevenLabs (cast.json elevenlabs_voice)
#   deploy/worker/elevenlabs.sh root@<worker-ip> off   back to Kokoro, the voices on the worker itself
# The key goes over SSH on standard input, so it never appears on screen, in the shell history or in a process list.
# "on" and "off" restart the worker; a video it is making then fails and is made again. Videos already made keep
# the voice they were made with. After "on", deploy/worker/deploy.sh checks both characters speak on ElevenLabs.
set -euo pipefail
WORKER="${1:?usage: deploy/worker/elevenlabs.sh root@<worker-ip> key|on|off}"
WHAT="${2:?usage: deploy/worker/elevenlabs.sh root@<worker-ip> key|on|off}"

case "$WHAT" in
  key)
    read -rsp "Paste the ElevenLabs API key (nothing will show), then press Enter: " KEY
    echo
    if [[ -z "$KEY" || "$KEY" == *" "* ]]; then
      echo "That does not look like an API key. Nothing was changed."
      exit 1
    fi
    printf 'ELEVENLABS_API_KEY=%s\n' "$KEY" | ssh "$WORKER" bash -c "'
      set -euo pipefail
      ENV_FILE=/etc/syllabyte-worker/env
      IFS= read -r LINE
      sed -i \"/^ELEVENLABS_API_KEY=/d\" \"\$ENV_FILE\"
      printf \"%s\n\" \"\$LINE\" >> \"\$ENV_FILE\"
    '"
    unset KEY
    echo "The worker has the ElevenLabs key. Videos still use Kokoro until: deploy/worker/elevenlabs.sh $WORKER on"
    ;;
  on | off)
    VALUE=$([ "$WHAT" = on ] && echo elevenlabs || echo kokoro)
    ssh "$WORKER" bash -c "'
      set -euo pipefail
      ENV_FILE=/etc/syllabyte-worker/env
      if [ $WHAT = on ] && ! grep -Eq \"^ELEVENLABS_API_KEY=.+\" \"\$ENV_FILE\"; then
        echo \"The worker has no ElevenLabs key yet: run this script with key first. Nothing was changed.\"; exit 1
      fi
      sed -i \"/^SYLLABYTE_TTS=/d\" \"\$ENV_FILE\"
      echo SYLLABYTE_TTS=$VALUE >> \"\$ENV_FILE\"
      systemctl restart syllabyte-worker
      echo \"New videos now speak with $VALUE.\"
    '"
    ;;
  *)
    echo "usage: deploy/worker/elevenlabs.sh root@<worker-ip> key|on|off"
    exit 1
    ;;
esac
