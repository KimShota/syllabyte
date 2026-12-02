#!/usr/bin/env bash
# Turns on the App Review account: the one account that signs in with a password, because Apple's reviewer can't open
# a sign-in link emailed to someone else. Run as root on the droplet:
#   bash /opt/syllabyte/apps/server/deploy/set-review-login.sh [email]      (default review@syllabyte.app)
# It makes a new random password and shows it once: paste the email and password into App Store Connect's review notes
# (TestFlight > Test Information > Sign-in information). Running it again replaces the password.
# To turn it off:  sed -i '/^SYLLABYTE_REVIEW_/d' /etc/syllabyte/env && systemctl restart syllabyte
set -euo pipefail
ENV_FILE=/etc/syllabyte/env
EMAIL="${1:-review@syllabyte.app}"
PASSWORD="$(openssl rand -hex 16)"  # 32 characters

sed -i '/^SYLLABYTE_REVIEW_EMAIL=/d;/^SYLLABYTE_REVIEW_PASSWORD=/d' "$ENV_FILE"
{
  echo "SYLLABYTE_REVIEW_EMAIL=$EMAIL"
  echo "SYLLABYTE_REVIEW_PASSWORD=$PASSWORD"
} >> "$ENV_FILE"

systemctl restart syllabyte
sleep 2
systemctl is-active syllabyte
echo
echo "App Review sign-in is on. For App Store Connect's review notes:"
echo "  Email:    $EMAIL"
echo "  Password: $PASSWORD"
echo "In the app: Sign in, then \"App Review? Sign in with a password\"."
