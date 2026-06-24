# DigitalOcean Docker Deployment Playbook

This document provides a step-by-step guide on how to build, push, and run your database analytics chatbot application on a DigitalOcean Droplet.

---

## 🔍 Dockerfile Double-Check Analysis

### 1. Backend Dockerfile (`backend/Dockerfile`)
* **Base Image**: `python:3.12-slim` (Excellent: lightweight and secure).
* **Dependencies**: Uses layer caching by copying `requirements.txt` and running `pip install` before copying the rest of the application files. This prevents rebuilding dependencies when code changes.
* **Production Recommendation**:
  * **Current CMD**: `CMD ["python", "app.py"]` runs the built-in Flask development server (Werkzeug). This is single-threaded by default and warning-prone in production.
  * **Recommendation**: Utilize `gunicorn` (already present in your `requirements.txt`). Run it with a single worker and multiple threads to share the PostgreSQL connection pool efficiently (as established to prevent slot exhaustion).
  * **Optimized Command**:
    ```dockerfile
    CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "8", "--timeout", "120", "app:app"]
    ```

### 2. Frontend Dockerfile (`frontend/Dockerfile`)
* **Multi-Stage Build**: Excellent architecture. The `builder` stage builds the Next.js assets, and the `runner` stage copies only the production dependencies and build outputs. This keeps the final image very compact.
* **Build-Time Argument**: The Dockerfile uses `ARG NEXT_PUBLIC_API_URL` and binds it during build time:
  ```dockerfile
  ARG NEXT_PUBLIC_API_URL
  ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
  ```
  > **IMPORTANT:**
  > Next.js compiles environment variables starting with `NEXT_PUBLIC_` directly into the client-side JavaScript bundle **at build time**. If you build the image without passing this argument, the frontend will be built with a blank API URL and fail to communicate with the backend. You **must** pass this argument during the `docker build` command.

---

## 🛠️ Deployment Architectures
You can deploy using one of two methods:
* **Method A (Standard Production Flow)**: Build images locally -> Push to DigitalOcean Container Registry (DOCR) -> Pull & run on Droplet via PuTTY/SSH.
* **Method B (Direct Build Flow)**: Push code to Droplet (SFTP/Git) -> Build and run directly on Droplet.

---

## 📋 Method A: Local Build & Registry Push (Recommended)

### Phase 1: Local Machine Configuration
1. **Install tools**: Ensure you have Docker Desktop and the DigitalOcean CLI (`doctl`) installed.
2. **Authenticate `doctl`**:
   ```bash
   doctl auth init
   ```
   *(Paste your DigitalOcean API personal access token when prompted)*.
3. **Initialize and Log in to DigitalOcean Container Registry (DOCR)**:
   ```bash
   # Create a registry (skip if you already have one)
   doctl registry create database-analytics-registry

   # Log in local Docker client to DOCR
   doctl registry login
   ```

### Phase 2: Build & Push Images
From your project root directory on your local machine:

1. **Build and Tag the Backend Image**:
   ```bash
   docker build -t registry.digitalocean.com/database-analytics-registry/chatbot-backend:latest ./backend
   ```
2. **Build and Tag the Frontend Image** (Specify your Droplet's IP or Domain):
   ```bash
   docker build --build-arg NEXT_PUBLIC_API_URL=http://<your-droplet-ip>:5000 -t registry.digitalocean.com/database-analytics-registry/chatbot-frontend:latest ./frontend
   ```
3. **Push to DigitalOcean Registry**:
   ```bash
   docker push registry.digitalocean.com/database-analytics-registry/chatbot-backend:latest
   docker push registry.digitalocean.com/database-analytics-registry/chatbot-frontend:latest
   ```

---

### Phase 3: Access Droplet via PuTTY
1. Open **PuTTY**.
2. Enter your Droplet's Public IP address in **Host Name (or IP address)**.
3. In the left panel, navigate to **Connection** -> **SSH** -> **Auth** -> **Credentials**.
4. Click **Browse** next to *Private key file for authentication* and select your `.ppk` file.
5. Click **Open**. Log in as `root` (or your sudo user).

---

### Phase 4: Configure and Run on Droplet (via PuTTY)
Once logged into the Droplet:

1. **Install Docker & Docker Compose** (if not already installed):
   ```bash
   sudo apt update
   sudo apt install -y docker.io docker-compose
   sudo systemctl enable --now docker
   ```
2. **Authenticate with DOCR on the Droplet**:
   Instead of installing `doctl` on the server, you can authenticate Docker directly using a DigitalOcean API Token:
   ```bash
   docker login registry.digitalocean.com -u <your-do-api-token> -p <your-do-api-token>
   ```
3. **Create the Project Directory and Configurations**:
   ```bash
   mkdir -p /app/database-chatbot && cd /app/database-chatbot
   ```
4. **Create the `.env` file**:
   ```bash
   nano .env
   ```
   *Paste your environment variables. Ensure the `DATABASE_URL` points to your managed database, and `SUPERTOKENS_CONNECTION_URI` is correctly set.*
5. **Create a `docker-compose.yml` file**:
   ```bash
   nano docker-compose.yml
   ```
   *Paste the following compose configuration:*
   ```yaml
   version: '3.8'

   services:
     backend:
       image: registry.digitalocean.com/database-analytics-registry/chatbot-backend:latest
       ports:
         - "5000:5000"
       env_file:
         - .env
       environment:
         - CHROMA_DB_PATH=/app/storage/chroma_db
       volumes:
         - chroma_data:/app/storage/chroma_db
       restart: always

     frontend:
       image: registry.digitalocean.com/database-analytics-registry/chatbot-frontend:latest
       ports:
         - "3000:3000"
       restart: always

   volumes:
     chroma_data:
   ```
6. **Launch the Stack**:
   ```bash
   docker-compose pull
   docker-compose up -d
   ```

---

## 📋 Method B: Direct Build on Droplet (No Container Registry)

If you do not want to use a registry, you can copy the code to the droplet and build it there.

1. **Connect via PuTTY** and navigate to your code directory on the Droplet.
2. **Create the local `docker-compose.yml`**:
   ```yaml
   version: '3.8'

   services:
     backend:
       build:
         context: ./backend
         dockerfile: Dockerfile
       ports:
         - "5000:5000"
       env_file:
         - ./backend/.env
       environment:
         - CHROMA_DB_PATH=/app/storage/chroma_db
       volumes:
         - chroma_data:/app/storage/chroma_db
       restart: always

     frontend:
       build:
         context: ./frontend
         dockerfile: Dockerfile
         args:
           - NEXT_PUBLIC_API_URL=http://<your-droplet-ip>:5000
       ports:
         - "3000:3000"
       restart: always

   volumes:
     chroma_data:
   ```
3. **Build and Run**:
   ```bash
   docker-compose up --build -d
   ```

---

## 🔒 Production Recommendations: Nginx & SSL
In production, you should run frontend and backend behind an Nginx reverse proxy using SSL (HTTPS).

1. **Install Nginx & Certbot**:
   ```bash
   sudo apt install -y nginx certbot python3-certbot-nginx
   ```
2. **Configure Nginx**:
   Create a site config `/etc/nginx/sites-available/chatbot`:
   ```nginx
   server {
       server_name chatbot.yourdomain.com;

       location /api/ {
           proxy_pass http://localhost:5000;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }

       location / {
           proxy_pass http://localhost:3000;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
3. **Enable Config & Request SSL**:
   ```bash
   sudo ln -s /etc/nginx/sites-available/chatbot /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   sudo certbot --nginx -d chatbot.yourdomain.com
   ```
   *(Ensure to update `NEXT_PUBLIC_API_URL` to `https://chatbot.yourdomain.com` in this setup).*
