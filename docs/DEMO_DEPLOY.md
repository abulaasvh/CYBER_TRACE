# Deploying the CYBERTRACE Static Web Demo (`frontend/out/`)

The static demo runs 100% in the browser with no backend, no database, no Docker, no Ollama, and no scanner service. All data is synthetic and loaded from `public/demo-data/`.

## Build the Static Output Locally
```bash
cd frontend
npm install
npm run demo:build
```
This produces the static bundle in `frontend/out/`.

---

## Option 1: Vercel
1. Import the repository into Vercel and set **Root Directory** to `frontend`.
2. Set **Build Command** to `npm run demo:build`.
3. Set **Output Directory** to `out`.
4. Add environment variable: `NEXT_PUBLIC_DEMO_MODE=true`.
5. Deploy. No backend environment variables or secrets are needed.

---

## Option 2: Netlify
1. Connect the repository in Netlify and set **Base directory** to `frontend`.
2. Set **Build command** to `npm run demo:build`.
3. Set **Publish directory** to `frontend/out`.
4. Add environment variable: `NEXT_PUBLIC_DEMO_MODE=true`.
5. Deploy (or drag-and-drop `frontend/out/` directly in Netlify Drop).

---

## Option 3: GitHub Pages (with `basePath`)
If hosting under `https://<username>.github.io/<repo-name>/`:
1. Build with `NEXT_PUBLIC_BASE_PATH`:
   - PowerShell:
     ```powershell
     cd frontend
     $env:NEXT_PUBLIC_DEMO_MODE="true"
     $env:NEXT_PUBLIC_BASE_PATH="/<repo-name>"
     npm run build
     ```
   - Bash:
     ```bash
     cd frontend
     NEXT_PUBLIC_DEMO_MODE=true NEXT_PUBLIC_BASE_PATH="/<repo-name>" npm run build
     ```
2. Add an empty `.nojekyll` file inside `frontend/out/` so GitHub Pages serves `_next/` assets.
3. Publish the `frontend/out/` folder to your `gh-pages` branch (or via GitHub Actions `actions/upload-pages-artifact`).
