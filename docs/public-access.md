# Public access without Tailscale

Tailscale Funnel gives the app a public HTTPS address, so a phone needs only a browser. The server computer must be on.

## Guards

| Guard | Rule |
|---|---|
| Invite code | A new account needs `WEIGHT_LOSS_INVITE_CODE`. Without this setting nobody can register. |
| Account limit | After 5 wrong passwords the account must wait 30 seconds. Each further wrong password doubles the wait, up to 15 minutes. A correct password or a password reset clears it. |
| Address limit | After 20 failed attempts one address must wait in the same way. Password-reset requests count as attempts. An attempt that the account limit refuses does not count. |
| Same answer | The text and the time of an answer do not show if a username or an email has an account. Only a person with the invite code can learn it, at registration. |

Threat model: in scope are strangers and bots that find the address, guess passwords or invite codes, create accounts, or use the server to send mail. Out of scope are a targeted attack from many addresses, and denial of service. A person who knows a username can make its owner wait up to 15 minutes for a new login; sessions that exist keep working.

The limits are in memory, so a restart clears them.

## Setup

Funnel allows only the ports 443, 8443 and 10000. Port 10000 is used here.

1. Put `WEIGHT_LOSS_INVITE_CODE` and `WEIGHT_LOSS_PUBLIC_URL=https://<host>.ts.net:10000` in `.env`. Password-reset mails use this address.
2. Restart the service.
3. Run `tailscale funnel --bg --https=10000 8000`.
4. Open the address on a phone without Tailscale. Enter a wrong password once, and make sure that the server log shows the public address of the phone, not `127.0.0.1`. The address limit needs it.

To stop public access, run `tailscale funnel --https=10000 off`.
