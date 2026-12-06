# OpenRoom 0.4

OpenRoom is a free, open-source, self-hosted music server and browser Remote. This version plays local and mounted-NAS music through MPD, supports multiple independent MPD zones, and includes a calibration editor with CamillaDSP configuration generation. OpenRoom code is licensed under Apache-2.0.

## Run on Linux

Use Python 3.11+, Node.js 22 and an installed MPD. The Core controls MPD on the server or zone host. Music plays through that host's audio output. The browser acts as the remote control.

1. Mount any SMB, NFS or removable storage and grant MPD read access. MPD builds and maintains its own music index. Set its music directory, playlists directory, and direct ALSA output using [the example](deploy/mpd.conf.example). Set the actual DAC address from `aplay -l` and restart MPD using your distribution's service manager. Start at a safe analog volume on a direct output with no software mixer.
2. Build the Remote and start the Core. The Debian and Windows packages already contain the prebuilt Remote. The source archive uses the npm build steps below.

   ```sh
   cd remote
   npm ci
   npm run build
   cd ..
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/uvicorn core.main:app --host 127.0.0.1 --port 8765
   ```

3. Open `http://127.0.0.1:8765/`. Use **Settings → Scan library** after adding the music folder. For desktop, tablet or phone control over the network, serve the same origin through an authenticated TLS reverse proxy on your LAN. Set `OPENROOM_ORIGIN` to the proxy origin, such as `https://openroom.home.example`. Keep MPD and the unauthenticated Core behind the proxy or on a trusted private network. The manifest makes the Remote eligible for installation in supporting browsers. The Core must be reachable during use.

For Docker on Linux, configure MPD separately on the host and use `docker compose up --build`. Compose uses host networking to reach MPD on loopback and binds the Remote to loopback. Keep the provided volume for SQLite data. Docker was not available in the build environment, so the image and Compose startup have not been exercised.

### Zones

Each zone uses its own MPD instance, queue, state and output. For several zones, provide JSON in `OPENROOM_ZONES` before starting the Core, for example:

```sh
export OPENROOM_ZONES='{"room":{"name":"Listening room","host":"127.0.0.1","port":6600},"office":{"name":"Office","host":"192.168.1.22","port":6600}}'
```

The optional `password` field authenticates the Core to MPD. Set it privately on the Core host. A zone indexes its own music path. Favorites use the indexed relative path, so use consistent paths when zones share a library. Use private network connectivity. Automatic discovery, synchronized grouping and playback transfer are pending.

### Calibration

1. Edit Left, Right and Stereo filters. Paste CSV, spreadsheet rows or REW filter exports and review the accepted entries and errors. Import REW measurement text separately and compare the measurement with its predicted EQ response. Physical measurements remain separate from saved EQ profiles.
2. Save or export a JSON profile. The graph and exported biquads share the same coefficients. The headroom estimate samples the combined EQ and channel gains from 20 Hz to 20 kHz. It does not measure live peaks or account for FIR gain. The selectable processing rate is the rate configured for CamillaDSP.
3. For actual processing, install CamillaDSP 4.1 separately. Use the exported profile and existing ALSA capture and playback devices to generate its configuration. The example assumes a fixed-rate PCM loopback path. Make MPD's loopback output rate and format match the profile and playback device, and select that MPD output exclusively when using CamillaDSP. Keep it disabled when using direct DAC playback. The DAC should be owned by only one path at a time.

   ```sh
   .venv/bin/python -m core.camilla openroom-calibration.json \
     --capture hw:Loopback,1,0 --playback hw:1,0 > room.json
   camilladsp --check room.json
   camilladsp room.json
   ```

Use `--fir-stereo correction.wav` or `--fir-left left.wav --fir-right right.wav` to add matching-rate integer PCM impulses. For FIR, set measured or conservatively chosen manual headroom in the profile before generating the configuration. A WAV inspection in the Remote shows impulse duration, which is distinct from processing latency. The browser does not activate live audio processing or claim to observe external DSP. The Signal Path reports MPD status and enabled outputs and keeps DAC and bit-perfect verification unverified.

### Verification

```sh
.venv/bin/pip install pytest httpx
.venv/bin/python -m pytest
OPENROOM_TEST_MPD="$(command -v mpd)" OPENROOM_TEST_CAMILLA="$(command -v camilladsp)" .venv/bin/python -m pytest
```

Set integration variables only for engines you have installed. The MPD integration test requires FFmpeg. Browser smoke tests require the Remote build, Playwright and its Firefox build. See [development status](PROGRESS.md) for verified capabilities and remaining work.

For a local direct ALSA zone, an operator may set `alsa_hw_params` in its zone settings to the corresponding kernel status file, such as `/proc/asound/card1/pcm0p/sub0/hw_params`. OpenRoom then displays the active format, channels and rate reported there. This telemetry does not verify the samples at the DAC input.

### Room Seating

In **Audio Lab → Room Seating**, set room dimensions and mark the two speaker positions. Take four REW corner sweeps using the same source, level and settings. Add two or more candidate seats and take a sweep at seated ear height for each one. Upload each text export at its corresponding position. OpenRoom compares the measured bass response from 25 to 250 Hz after matching the median level and highlights the smoothest measured seat. It uses corners as reference measurements and does not infer the response of an unmeasured seat. Use the same speaker configuration for every sweep. Moving a measurement marker clears that measurement so you can replace it at the new position. The room session stays in the Remote browser.

### Reserved Groq setting

An operator may set `GROQ_API_KEY` in the Core environment. Keep it out of Git and release files. Settings shows whether the key is configured, and OpenRoom makes no Groq calls. Seating operates locally with or without the key.

Packaged builds and source release instructions are in [Releases](docs/RELEASES.md).


### Windows desktop

Extract the Windows ZIP and open `Launch.exe`. Choose your music folder on first launch. The app starts a private MPD 0.25.1 on loopback, starts the Core, and opens its native WebView2 window. The default Windows output uses WASAPI shared mode and a software mixer. Use Settings → Scan library if the library is empty. To choose another folder, run `Launch.exe --choose-music` after closing the app.

Close the window to stop its Core and MPD. If it hangs, run `Kill.exe` from the same folder. It targets the managed OpenRoom process group. Windows needs the Microsoft Edge WebView2 Evergreen Runtime. MPD and the Core logs are in `%LOCALAPPDATA%\OpenRoom`. An explicitly configured remote `OPENROOM_ZONES` bypasses the bundled local MPD.

### Updating Windows

For a registered Windows installation, run the standalone Setup and Update executable, select Install a new copy, and choose a new or empty folder. Search for OpenRoom in Windows to launch it from the Start menu. Check Create a desktop shortcut during setup if you also want a desktop icon. For portable use, extract the Windows ZIP and run `Launch.exe`.

To upgrade, close OpenRoom and run the same standalone executable from outside the OpenRoom folder, and select Update an existing copy. Select a registered copy by version and path, or browse to the portable copy's `Launch.exe`. The updater verifies its embedded payload, keeps a backup beside the selected folder, and preserves per-user library settings and data. Start `Launch.exe` from the original folder after updating.

### TIDAL catalog and playback

Open **TIDAL → Connect TIDAL**, sign in with your regular TIDAL account in your browser, and approve read access to My Collection. OpenRoom uses the product's registered TIDAL application and PKCE. Listeners need no developer credentials. OpenRoom can search the catalog and show saved tracks, albums, and artists. Select **Play** beside a track or album to open the official TIDAL player in OpenRoom. Full tracks require a TIDAL subscription and sign-in in the player. Use **Open in TIDAL** if your browser or desktop webview cannot play the embed.

Sign-in uses the standard local OpenRoom address on port 8765. Keep the generated `tidal-account-config.yml` private. Choose **Disconnect** to remove the local sign-in. Existing operator-provided client credentials remain available for catalog search.


### Configuration files

OpenRoom stores per-user settings in `config/` under `%LOCALAPPDATA%\OpenRoom` on Windows or `${XDG_CONFIG_HOME:-~/.config}/openroom` on Debian. Set `OPENROOM_CONFIG_DIR` to override the full config directory. The portable and installed Windows builds share this location. OpenRoom migrates settings from older versions when it first needs them.

| File | Settings |
| --- | --- |
| `tidal-account-config.yml` | Local OAuth refresh token, managed by OpenRoom |
| `tidal-config.yml` | `client_id`, `client_secret`, `country_code` |
| `groq-config.yml` | `api_key` |
| `desktop-config.yml` | `music`, the Windows music folder |
| `playback-config.yml` | `buffer_mib`, the managed Windows MPD buffer |
| `zones-config.yml` | `zones`, a mapping of zone IDs to MPD connection settings |
| `remote-config.yml` | Selected `zone` |
| `addons-config.yml` | `radio_enabled` and optional `stations` |
| `dsp-config.yml` | Saved calibration profiles by name |
| `updates-config.yml` | GitHub `repository` and optional read-only `token` |

Keep API keys in the per-user configuration and out of release files. OpenRoom migrates your existing `tidal.env` to YAML. TIDAL environment variables take precedence. Favorites, the MPD library, playlists, and browser Room Seating measurement sessions keep their existing data stores.


### Add-ons and playback buffer

Enable Internet Radio under **System → Add-ons**. Set `stations` in `addons-config.yml` to a YAML list or set `OPENROOM_RADIO_STATIONS` on the Core to a JSON array of trusted station names and stream URLs, for example `[{"name":"My station","url":"https://example.org/live.mp3"}]`, then restart to load your server environment. The selected MPD zone plays the configured station. TIDAL remains available independently of add-on settings.

Under **Settings → Playback buffer**, managed Windows MPD can reserve 2–32 MiB for decoded audio. Restart OpenRoom to apply it. Separately managed MPD instances, including Debian’s system MPD, use `audio_buffer_size` in their own MPD configuration. This buffer stays in memory and does not store audio files or supply offline playback.
