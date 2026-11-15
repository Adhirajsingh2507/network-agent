# network-agent: Android app

The phone side of network-agent. It shows the live run feed, lets you approve, edit or skip drafts, lists your contacts, and controls the schedule. It talks only to your own laptop, over Tailscale, with your API token.

Setup and build steps are in the main [README](../README.md#phase-4-the-android-app).

Dev commands:
```bash
npm install
npx expo start                                          # dev server
npx tsc --noEmit && npx expo lint                       # checks
npx eas-cli@latest build -p android --profile preview   # APK (uploads only app/, see ../.easignore)
```

Per-user settings (Expo owner, project ID, Android package, optional custom icon) go in `app.local.json` (git-ignored). Copy `app.local.example.json` to start.
