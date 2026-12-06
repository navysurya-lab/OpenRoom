# OpenRoom development progress

## Implemented in 0.1

- Linux Core with FastAPI, SQLite WAL for favorites and calibration profiles, and one independently controlled MPD server per zone.
- Responsive React and TypeScript Remote with a library browser, search, artwork, play queues, favorites, stored playlists, transport, zone selector, signal path and install manifest.
- MPD mounts and scans the library using its native database. Direct Linux ALSA is configured in MPD. OpenRoom reports daemon stream format, selected outputs and optional kernel ALSA telemetry.
- Calibration editor supports Left, Right and Stereo EQ, combined headroom estimates, gain, delay, polarity, numerical and REW EQ imports, measurement overlays and predicted corrected magnitude, integer PCM WAV inspection and JSON profiles.
- Exported profiles configure real CamillaDSP processing, including matching-rate FIR, using an operator-managed chain. Apache-2.0 source, native setup and Docker Compose build instructions are included.

## Verified in the Local VM

- MPD 0.23.12 indexed tagged FLAC, served artwork and played through its PCM pipe output. The concatenated capture of two 44.1 kHz, 16-bit stereo tracks exactly matched the concatenated source samples, including their boundary.
- CamillaDSP 4.1.3 processed a known stereo PCM signal using generated left EQ, delay and polarity plus a right FIR. The test compared actual output samples against the expected amplitudes and phase.
- Firefox smoke test exercised navigation, DSP graph recomputation, profile persistence and mobile layout at 360 px. The production frontend build passed TypeScript checking.
- The Local VM exposes no audio device. Physical ALSA playback, DAC bit-perfect verification, automatic rate switching across physical modes and native DSD still need hardware qualification. Docker startup has not been tested.

## Remaining

- Library scalability and metadata enrichment with MusicBrainz, full discovery views, history and advanced filtering.
- In-app live CamillaDSP control, safe switching and bypass, clipping and peak telemetry, volume-matched A/B, FIR-aware headroom, separate applied profiles per zone, and expanded room target/graph controls.
- HQPlayer control integration and testing with licensed Desktop and Embedded installations. No proprietary binaries are packaged.
- Authorized TIDAL catalog, account integration and eligible embeds. Public developer terms limit full-length playback to eligible embeds. Native DAC, external DSP and HQPlayer routing would require explicit authorization.
- Endpoint discovery, synchronized grouping, transfers and Snapcast integration.
- Cross-platform device qualification and native packaging.

## Implemented in 0.2

- Room Seating guides four REW corner measurements, speaker placement and ear-height seat measurements. It automatically ranks measured seats using a level-normalized bass score and keeps corner references separate.
- Groq is an optional server-only configuration. The API exposes configuration status without returning the key, and no feature calls Groq.
- The release workflow uses Git tags and ships source, an amd64 Debian package and a portable x64 Windows build.

## Implemented in 0.3

- Windows portable release starts its bundled MPD 0.25.1 and Core from Launch.exe, asks for a local music folder, and uses an embedded WebView2 window. Kill.exe signals the managed instance and terminates its private process group if needed.
- Debian declares MPD as a required package, and the Debian 12 archive includes the distribution MPD package. The Windows and Debian paths both keep MPD on the local machine when using the local default configuration.
- Windows binaries are cross-compiled. Native Windows WebView2 and WASAPI testing remain pending.

## Implemented in 0.4

- A separate offline Windows updater validates its bundled release, asks for the original Launch.exe folder, stages the version swap, and keeps the previous version as a backup.
- TIDAL is a base feature. Its new read-only catalog search uses official V2 OAuth client credentials. Live TIDAL access depends on a configured developer app and was not tested with real credentials.
- The Add-ons page independently enables bundled Internet Radio. Managed Windows MPD supports an adjustable 2–32 MiB in-memory decoded audio buffer.

## 0.5.0

- Windows ships as a portable ZIP and a per-user standalone installer. Each installed copy records its location and version in the registry.
- The same standalone executable handles updates. It lists registered copies and accepts a portable copy's `Launch.exe`. Updating keeps a backup beside the selected folder.

## 0.5.1

- Windows setup registers an OpenRoom Start menu shortcut and offers an optional desktop shortcut for installs and registered upgrades.

## 0.5.2

- Numeric fields in DSP Studio and Room Seating can be cleared and retyped. Empty or out-of-range drafts leave the last valid value in use.
