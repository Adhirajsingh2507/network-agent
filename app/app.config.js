// Per-user settings live in app.local.json (git-ignored; copy app.local.example.json).
// EAS uploads it anyway because .easignore, not .gitignore, decides what goes to the build server.
const fs = require('fs');
const path = require('path');

module.exports = ({ config }) => {
  const file = path.join(__dirname, 'app.local.json');
  const local = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
  const pkg = local.package ?? config.android.package;
  return {
    ...config,
    ...(local.owner ? { owner: local.owner } : {}),
    ios: { ...config.ios, bundleIdentifier: pkg },
    android: { ...config.android, package: pkg },
    extra: { ...config.extra, ...(local.projectId ? { eas: { projectId: local.projectId } } : {}) },
  };
};
