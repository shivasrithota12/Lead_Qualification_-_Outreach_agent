# Lead Qualification & Outreach Agent

An AI-powered full-stack application that automates lead qualification and personalized outreach using OpenAI's GPT-4o. The system ingests leads, scores and qualifies them based on configurable criteria, and generates tailored outreach messages — all through a clean React dashboard backed by a FastAPI service.

---

## Table of Contents

- [Overview](#overview)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Setup Instructions](#setup-instructions)
  - [1. Clone the Repository](#1-clone-the-repository)
  - [2. Configure Environment Variables](#2-configure-environment-variables)
  - [3. Run with Docker Compose](#3-run-with-docker-compose)
  - [4. Run Locally (Without Docker)](#4-run-locally-without-docker)
- [Environment Variables](#environment-variables)
- [Usage](#usage)
- [API Reference](#api-reference)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

The **Lead Qualification & Outreach Agent** streamlines B2B sales pipelines by:

- **Ingesting leads** from CSV uploads, form submissions, or API integrations
- **Qualifying leads** automatically using AI-driven scoring against your ideal customer profile (ICP)
- **Generating outreach emails** personalized to each lead's industry, role, and pain points
- **Tracking outreach status** — sent, opened, replied, converted — in a unified dashboard
- **Providing analytics** on conversion rates and pipeline health

---

## Tech Stack

| Layer       | Technology                          |
|-------------|-------------------------------------|
| Frontend    | React 18, Vite, TypeScript, Tailwind CSS |
| Backend     | Python 3.11, FastAPI, SQLAlchemy    |
| Database    | PostgreSQL 15                       |
| AI          | OpenAI GPT-4o via `openai` SDK      |
| Auth        | JWT (python-jose), bcrypt           |
| Containers  | Docker, Docker Compose              |
| Migrations  | Alembic                             |

---

## Project Structure

```
Lead Qualification & Outreach Agent/
├── backend/
│   ├── app/
│   │   ├── api/          # Route handlers
│   │   ├── core/         # Config, security, deps
│   │   ├── models/       # SQLAlchemy ORM models
│   │   ├── schemas/      # Pydantic schemas
│   │   ├── services/     # Business logic & AI calls
│   │   └── main.py       # FastAPI app entrypoint
│   ├── alembic/          # Database migrations
│   ├── tests/
│   ├── .env.example
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/     # API client
│   │   └── main.tsx
│   ├── .env.example
│   ├── Dockerfile
│   ├── index.html
│   └── package.json
├── docker-compose.yml
├── .gitignore
└── README.md
```

---

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (recommended) — or Python 3.11+ & Node.js 18+
- An [OpenAI API key](https://platform.openai.com/api-keys)
- Git

---

## Setup Instructions

### 1. Clone the Repository

```bash
git clone https://github.com/your-org/lead-qualification-outreach-agent.git
cd "Lead Qualification & Outreach Agent"
```

### 2. Configure Environment Variables

Copy the example env files and fill in your values:

```bash
# Backend
cp backend/.env.example backend/.env

# Frontend
cp frontend/.env.example frontend/.env
```

Edit `backend/.env` and set at minimum:
- `SECRET_KEY` — a long random string (e.g., `openssl rand -hex 32`)
- `OPENAI_API_KEY` — your OpenAI key

### 3. Run with Docker Compose

```bash
docker compose up --build
```

Services will be available at:
- **Frontend**: http://localhost:5173
- **Backend API**: http://localhost:8000
- **API Docs (Swagger)**: http://localhost:8000/docs
- **PostgreSQL**: localhost:5432

To run in detached mode:

```bash
docker compose up --build -d
```

To stop all services:

```bash
docker compose down
```

To stop and remove volumes (resets the database):

```bash
docker compose down -v
```

### 4. Run Locally (Without Docker)

**Backend:**

```bash
cd backend
python -m venv venv
# Windows
venv\Scripts\activate
# macOS/Linux
source venv/bin/activate

pip install -r requirements.txt

# Apply database migrations
alembic upgrade head

# Start the development server
uvicorn app.main:app --reload --port 8000
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev
```

---

## Environment Variables

### Backend (`backend/.env`)

| Variable                    | Description                                      | Default / Example                                              |
|-----------------------------|--------------------------------------------------|----------------------------------------------------------------|
| `DATABASE_URL`              | PostgreSQL connection string                     | `postgresql://leadagent:leadagent123@localhost:5432/leadagent_db` |
| `SECRET_KEY`                | JWT signing secret (keep this private!)          | `your-secret-key-here`                                         |
| `OPENAI_API_KEY`            | OpenAI API key                                   | `sk-...`                                                       |
| `OPENAI_MODEL`              | OpenAI model to use                              | `gpt-4o`                                                       |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT token TTL in minutes                       | `60`                                                           |
| `ALGORITHM`                 | JWT signing algorithm                            | `HS256`                                                        |

### Frontend (`frontend/.env`)

| Variable             | Description                  | Default                    |
|----------------------|------------------------------|----------------------------|
| `VITE_API_BASE_URL`  | Backend API base URL         | `http://localhost:8000`    |

---

## Usage

1. **Register / Log in** at http://localhost:5173
2. **Upload leads** via CSV (navigate to Leads → Import) or add them manually
3. **Run qualification** — select leads and click "Qualify with AI"; each lead receives a score and qualification reason
4. **Generate outreach** — select qualified leads and click "Generate Outreach"; personalized emails are drafted instantly
5. **Review & send** — edit the generated drafts, then mark as sent or integrate with your email provider
6. **Track results** — the Dashboard shows pipeline stats, open rates, and reply rates

---

## API Reference

Interactive API documentation is available at:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

Key endpoints:

| Method | Endpoint                    | Description                     |
|--------|-----------------------------|---------------------------------|
| POST   | `/api/auth/register`        | Register a new user             |
| POST   | `/api/auth/login`           | Obtain JWT access token         |
| GET    | `/api/leads`                | List all leads                  |
| POST   | `/api/leads`                | Create a lead                   |
| POST   | `/api/leads/import`         | Bulk import leads from CSV      |
| POST   | `/api/leads/{id}/qualify`   | AI-qualify a single lead        |
| POST   | `/api/leads/{id}/outreach`  | Generate outreach email for lead|
| GET    | `/api/analytics/summary`    | Pipeline analytics summary      |

---

## Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Commit your changes: `git commit -m "feat: add your feature"`
4. Push to your fork: `git push origin feature/your-feature`
5. Open a Pull Request

Please follow [Conventional Commits](https://www.conventionalcommits.org/) for commit messages.

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
