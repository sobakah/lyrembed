# Server mode

With `--listen`, lyrembed answers the other devices at home instead of only your own computer, for example from a container on the NAS that holds your music.

```bash
LYREMBED_PROXY_KEY_FILE=/run/secrets/proxy_key \
  lyrembed --listen 0.0.0.0:8080 --root /music --allow-host nas.local:8443
```

**Don't forward the port from your router.** Server mode is made for your home network.

## The login

lyrembed starts only with exactly one of these two:

- **A reverse proxy logs in** (Caddy with `basic_auth`, say). The proxy adds a secret key to every request, in the header `X-Proxy-Key`. Set `LYREMBED_PROXY_KEY_FILE` to a file that holds the key. Requests without it are refused, so nobody gets in around the proxy.
- **lyrembed asks for a password.** Set `LYREMBED_PASSWORD_FILE` to a file that holds it. After five wrong tries in a minute, an address has to wait.

A line break at the end of the file doesn't count.

## Options

| Option | Meaning |
|---|---|
| `--listen ADDRESS:PORT` | Where lyrembed answers |
| `--root FOLDER` | The only folder the page may open. Paths and links that lead out of it are refused |
| `--allow-host NAME[:PORT]` | A name your browsers use for the server. Other names are refused, except `localhost`. Can be given more than once |
| `--behind-https` | With the password: a proxy in front speaks HTTPS |
| `--allow-return URL` | A page outside this computer that a page opened through the network API may go back to |
| a folder | Where new pages start, inside `--root`. Without it they start with the folder picker |

`--listen` can't be combined with `--auto`, `--return-url`, the D-Bus options or the app menu options.

For programs on other computers, set `LYREMBED_API_KEYS_FILE`; see [The network API](INTERFACES.md#the-network-api).

## What's different on the page

- Each visit gets a page of its own, so your phone and your laptop can work on different albums. Reloading keeps the page. A page nobody has used for 12 hours goes, unless a bulk run is still going on.
- Two bulk runs never work on the same folder, or on one inside the other.
- Closing the tab ends nothing, and a bulk run goes on without a page.
- The page is in each browser's language, unless you choose one in the settings.
- There is no **Quit**, no update check, no **Open in Picard** and no **Import a CD**. With lyrembed's own password there is **Log Out**.

## In a container

- Stop it with SIGINT (`STOPSIGNAL SIGINT`). Bulk runs then finish their current track.
- Update lyrembed with a new image.
- Keep the config folder (`~/.config/lyrembed`) and the backups (`~/.local/state/lyrembed`) on a volume.
- Don't edit the same album on the server and on your computer at the same time.
