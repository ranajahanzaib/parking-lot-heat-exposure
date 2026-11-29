# Thermal Atlas web application

This Next.js application is part of the [Thermal Atlas repository](../../README.md). Use the repository root for installation, local development, data processing, and testing instructions.

The browser calls the FastAPI service at `NEXT_PUBLIC_API_URL`. This variable is embedded when the frontend is built; configure it before `make build` or the web container build. The local default is `http://localhost:8000`.
