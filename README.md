# IRON 1 - Backend API

Production-grade FastAPI backend for the **IRON 1 - Professional Ironing & Fabric Care** platform with Supabase PostgreSQL integration.

---

## 🚀 Quick Deployment to Railway

### 1. Push to GitHub
Ensure the latest code is on branch `master` or `main` of your repository:
```bash
https://github.com/iMaginarParas/ironone
```

### 2. Deploy on Railway
1. Open [railway.app](https://railway.app/) and sign in.
2. Click **+ New Project** -> **Deploy from GitHub repo**.
3. Select `iMaginarParas/ironone`.
4. Railway will automatically detect Python and Nixpacks configuration.

### 3. Set Environment Variables in Railway
Go to **Settings** -> **Variables** in your Railway service and add:

| Variable | Description | Example / Default |
|---|---|---|
| `PORT` | Auto-provided by Railway | Default `8000` |
| `DEBUG` | Production debug mode | `False` |
| `SUPABASE_URL` | Your Supabase project URL | `https://xxxx.supabase.co` |
| `SUPABASE_ANON_KEY` | Your Supabase anonymous public key | `eyJhbGci...` |
| `SUPABASE_SERVICE_ROLE_KEY` | Optional: Supabase service role key (for admin tasks) | `eyJhbGci...` |

*(Note: The backend has built-in graceful fallback. If Supabase keys are not set initially, it boots with local mock data for testing.)*

### 4. Generate Public Domain
1. In Railway, go to **Settings** -> **Networking** -> **Generate Domain**.
2. You will get a domain like:
   `https://ironone-production.up.railway.app`
3. Verify your service:
   - Root status: `https://<your-railway-domain>/`
   - Health check: `https://<your-railway-domain>/health`
   - Interactive Swagger API docs: `https://<your-railway-domain>/docs`

---

## 📱 Connect Flutter App to Railway Backend

In `frontend/lib/core/config/app_config.dart`, update the API base URL:

```dart
class AppConfig {
  static const String liveApiUrl = 'https://ironone-production.up.railway.app/api/v1';

  static String get apiBaseUrl {
    // Return live Railway API URL
    return liveApiUrl;
  }
}
```

---

## 🛠 Local Development

```bash
# 1. Create and activate virtual environment
python -m venv venv
venv\Scripts\activate   # On Windows
# source venv/bin/activate # On macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy environment configuration
cp .env.example .env

# 4. Run development server
python run.py
# or
uvicorn app.main:app --reload --port 8000
```
