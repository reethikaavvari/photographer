<<<<<<< HEAD
# CaptureMoments (AWS Architecture)

CaptureMoments is a photography booking platform connected for **AWS Amplify** (frontend), **AWS EC2** (Flask backend), **Amazon DynamoDB** (database), **Amazon S3** (portfolio image storage), and **Amazon SNS** (booking and registration notifications).

## Project Structure

- `frontend/` — Static HTML/CSS/JS frontend for **AWS Amplify** (`index.html`, `photographer-register.html`, `my-bookings.html`, `photographer-dashboard.html`, `config.js`, `style.css`, `script.js`)
- `backend/` — Flask REST API (`app.py`), DynamoDB data layer (`database.py`), S3 & SNS helpers (`aws_services.py`), and one-time AWS resource setup (`aws_setup.py`)
- `amplify.yml` — AWS Amplify build configuration (`appRoot: frontend`)
- `start_local.bat` — One-click local Windows launcher

---

## 1. Run Locally on Laptop (Demo)

`backend/.env` is preconfigured with `AWS_MODE=local` (gitignored) so you can test the complete frontend + backend + DynamoDB-compatible schema + local S3/SNS simulation before deploying to AWS:

```powershell
cd backend
C:\Users\SURESH\AppData\Local\Python\bin\python.exe app.py
```

Or double-click `start_local.bat`, then open:

`http://127.0.0.1:5000`

---

## 2. Deploy on AWS from GitHub

### Step A — Push to GitHub
```bash
git add .
git commit -m "Migrate CaptureMoments to AWS Amplify, EC2, DynamoDB, S3, and SNS"
git push origin main
```

### Step B — Backend on AWS EC2 + DynamoDB + S3 + SNS
1. Launch an Ubuntu EC2 instance and attach an IAM Role with permissions for **DynamoDB**, **S3**, and **SNS** (and open inbound TCP port `5000` or `80`/`443` in the Security Group).
2. SSH into EC2, clone your GitHub repo, and configure `backend/.env`:
   ```bash
   cd alpha/backend
   cp .env.example .env
   nano .env
   ```
3. Run the setup script to create the DynamoDB tables (`capturemoments_users`, `capturemoments_photographers`, `capturemoments_bookings`), S3 bucket, and SNS topic:
   ```bash
   chmod +x deploy/ec2_setup.sh
   ./deploy/ec2_setup.sh
   ```
4. For always-on background execution, install `backend/deploy/capturemoments.service` with `systemd`.

### Step C — Frontend on AWS Amplify
1. Open **AWS Amplify Console** -> **Create new app** -> **GitHub** -> select your repository and branch (`main`).
2. Check **"My app is a monorepo"** and set root directory to `frontend` (uses `amplify.yml`).
3. Under **Environment variables**, add:
   - `API_BASE_URL` = `http://<YOUR_EC2_PUBLIC_IP>:5000` (or your HTTPS EC2 domain)
4. Deploy! Note: if Amplify is `https://` and EC2 is plain `http://`, either put HTTPS in front of EC2 (Nginx + Certbot / ALB / CloudFront) or browsers will block mixed-content requests.
=======
# photographer
>>>>>>> c896547aff8d9e32136a5c1cda8499b9d4d50aaf
