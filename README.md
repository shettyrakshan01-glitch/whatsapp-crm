# PulseDesk CRM — Multi-Tenant Telecalling + WhatsApp Cloud API SaaS

## Quick Start (Local Windows Demo)

### 1. Backend (FastAPI — Port 8000)
```powershell
cd telecall-whatsapp-crm\backend
.\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 2. Web Frontend (Next.js — Port 3001)
```powershell
cd telecall-whatsapp-crm\web
npm.cmd run start -- -p 3001
```

### 3. Production Postgres + Redis + MinIO (when Docker is installed)
```powershell
docker compose -f infra/docker-compose.yml up -d
```

## Demo Credentials (All 5 Phases)

| Tenant | Role | Portal | Email | Password |
| :--- | :--- | :--- | :--- | :--- |
| Platform | Super Admin | `/login/superadmin` | `superadmin@pulsedesk.com` | `SuperAdmin@123` |
| Apex Health Foundation (Enterprise) | Admin | `/login/admin` | `admin@apex.com` | `Admin@123` |
| Apex Health Foundation (Enterprise) | Manager | `/login/admin` | `manager@apex.com` | `Manager@123` |
| Apex Health Foundation (Enterprise) | Agent | `/login/agent` | `rahul@apex.com` | `Agent@123` |
| Apex Health Foundation (Enterprise) | Agent | `/login/agent` | `priya@apex.com` | `Agent@123` |
| BrightEdu Advisors (Growth) | Admin | `/login/admin` | `admin@brightedu.com` | `Admin@123` |
| BrightEdu Advisors (Growth) | Agent | `/login/agent` | `amit@brightedu.com` | `Agent@123` |
