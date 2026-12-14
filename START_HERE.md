# START HERE (Windows, step by step)

## 1. Tools install karo (ek baar)
1. **Docker Desktop**: https://www.docker.com/products/docker-desktop (install ke baad open karo, "Engine running" dikhna chahiye)
2. **Git**: https://git-scm.com/download/win
3. **VS Code**: https://code.visualstudio.com
4. (Optional, tests ke liye) **Python 3.12**: https://www.python.org/downloads (installer mein "Add python.exe to PATH" tick karo)

## 2. ZIP extract karo
ZIP ko `C:\Projects\devops-control-center` jaise folder mein extract karo. VS Code mein is folder ko open karo,
phir menu: Terminal -> New Terminal.

## 3. .env file banao
```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```
Python nahi hai to koi bhi lambi random string use kar sakte ho. `.env` file kholo aur ye 3 values badlo:
- `SECRET_KEY=` upar wali lambi string
- `POSTGRES_PASSWORD=` koi strong password
- `ADMIN_PASSWORD=` apna login password (kam se kam 10 characters)

## 4. Chalao
```powershell
docker compose up --build
```
Pehli baar 3-5 minute lagte hain. Jab logs mein "Listening at: http://0.0.0.0:5000" dikhe, browser mein kholo:
**http://localhost:5000** -> username `admin`, password wahi jo `.env` mein `ADMIN_PASSWORD` rakha.

Band karne ke liye `Ctrl + C`, phir `docker compose down` (data bacha rehta hai).

## 5. Docker containers dashboard mein dekhne hon (optional)
```powershell
docker compose -f docker-compose.yml -f docker-compose.docker-monitoring.yml up --build
```

## 6. Tests chalao (optional)
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```
Expected: `41 passed`.

## 7. GitHub pe daalo aur deploy karo
```powershell
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/<tumhara-username>/devops-control-center.git
git push -u origin main
```
Phir README.md ke "CI/CD" aur "Deploy to Render" sections follow karo (secrets: DOCKERHUB_USERNAME, DOCKERHUB_TOKEN, ...).
`.env` file kabhi GitHub pe push mat karna (.gitignore already block karta hai).

## Common errors
| Error | Fix |
|---|---|
| `POSTGRES_PASSWORD ... Set in your .env` | `.env` file nahi bani ya value khali hai |
| `Cannot connect to the Docker daemon` | Docker Desktop start karo |
| `port is already allocated` | `.env` mein `APP_PORT=5001` karo |
| Login nahi ho raha | `ADMIN_PASSWORD` 10+ characters ka hona chahiye; DB volume purana hai to `docker compose down -v` (data delete hota hai) phir dobara up |
| Docker page "not connected" dikhata hai | Step 5 wali command use karo |
