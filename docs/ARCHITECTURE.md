# OpenRoom architecture

Build in this order.

1. Establish a Linux Core and a responsive browser Remote. MPD owns decoding, scheduling and audio output. The control layer maps one separately configured MPD instance to each zone. Mounted NAS shares look like local folders to the daemon.
2. Deliver a read-only indexed library, search, persistent listening state and playback control. Surface daemon status and keep hardware evidence separate from source tags.
3. Qualify direct ALSA hw devices at their actual supported rates. Capture and compare output against known PCM vectors before assigning verified bit-perfect status. Repeat with the intended DSD transport and DAC.
4. Use CamillaDSP for PCM processing and FIR. Retain a separate direct path. Generate an identical biquad representation for analysis and eventual engine deployment. Check engine output and transitions before adding live activation.
5. Add HQPlayer as a separate per-zone adapter after testing against both proprietary products. Discover capabilities from the connected instance. Use one DSP engine per path.
6. Use the public TIDAL API under its terms. Official embeds are the documented full-length route for eligible subscribers. External DSP, HQPlayer routing and direct DAC streaming require explicit authorization and are outside that route.
7. Add Snapcast for synchronized PCM with an explicit negotiated rate. Independent high-resolution zones keep their existing path.

## Dependency decisions

- MPD provides proven playback and direct ALSA and DSD capabilities. It is installed separately by the operator under its upstream license. https://mpd.readthedocs.io/en/stable/user.html
- CamillaDSP is GPL-3.0-only or MPL-2.0 depending on build options. Keep it out of the native bypass path. https://github.com/HEnquist/camilladsp
- Snapcast is a separate service and may require fixed-format PCM. https://github.com/Snapcast/snapcast
- Signalyst publishes control documentation and utilities. A licensed installation is required for interoperability tests. https://signalyst.com/downloads/
- TIDAL restricts playback to authorized interfaces. https://developer.tidal.com/documentation/guidelines/guidelines-developer-terms-3_0
- Prefer FastAPI, SQLite and React with TypeScript for the Core and Remote. Keep real-time samples outside Python. Ship source and installation instructions before hardware packaging.

## Runtime boundary

The first release serves one same-origin Remote. Keep the listening port on loopback by default. Put TLS and authentication at a trusted reverse proxy before exposing it to other networks. MPD control sockets belong on a trusted private network. Treat user-supplied metadata as plain text.
