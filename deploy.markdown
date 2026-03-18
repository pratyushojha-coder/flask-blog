# 🚀 Deploy FlaskBlog on AWS using Docker

Complete step-by-step guide to deploy your Flask blog on AWS using Docker,
RDS (PostgreSQL), ElastiCache (Redis), and EC2.

---

## 📐 Architecture Overview

```
Internet
    │
    ▼
Route 53 (DNS)
    │
    ▼
Application Load Balancer (HTTPS :443)
    │
    ▼
EC2 Instance (t3.micro / t3.small)
├── Nginx (reverse proxy, serves static files)
├── Docker Container → Gunicorn → Flask App
├── Docker Container → Celery Worker (optional)
│
├── RDS PostgreSQL (managed database)
├── ElastiCache Redis (cache + sessions)
└── S3 (static files + uploads)
```

---

## 📋 Prerequisites

- AWS account with billing enabled
- AWS CLI installed on your local machine
- Docker installed locally
- Your domain name (optional but recommended)
- FlaskBlog source code

---

## PART 1 — Local Preparation

### Step 1.1 — Install and Configure AWS CLI

```bash
# Install AWS CLI
pip install awscli

# Configure with your credentials
# Get these from: AWS Console → IAM → Users → Your User → Security Credentials
aws configure
# AWS Access Key ID: AKIA...
# AWS Secret Access Key: ...
# Default region: ap-south-1   (Mumbai) or us-east-1 (N. Virginia)
# Default output format: json
```

### Step 1.2 — Create a Production .env File

Create `production.env` (never commit this):

```bash
FLASK_ENV=production
SECRET_KEY=generate-with-python-secrets-token-hex-32
DATABASE_URL=postgresql://flaskblog:YOUR_DB_PASSWORD@YOUR_RDS_ENDPOINT:5432/flaskblog
REDIS_URL=redis://YOUR_ELASTICACHE_ENDPOINT:6379/0
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=your@gmail.com
MAIL_PASSWORD=your-gmail-app-password
SITE_NAME=Your Blog Name
SITE_DESCRIPTION=Your blog description
```

Generate a secure SECRET_KEY:
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

---

## PART 2 — AWS Infrastructure Setup

### Step 2.1 — Create a VPC (Virtual Private Cloud)

A VPC is your isolated network on AWS. Think of it as your own private data center.

```bash
# Create VPC
aws ec2 create-vpc \
  --cidr-block 10.0.0.0/16 \
  --tag-specifications 'ResourceType=vpc,Tags=[{Key=Name,Value=flaskblog-vpc}]'

# Note the VpcId from output: vpc-xxxxxxxxx
VPC_ID=vpc-xxxxxxxxx

# Enable DNS hostnames (required for RDS)
aws ec2 modify-vpc-attribute --vpc-id $VPC_ID --enable-dns-hostnames

# Create 2 public subnets in different availability zones (required for RDS)
aws ec2 create-subnet \
  --vpc-id $VPC_ID \
  --cidr-block 10.0.1.0/24 \
  --availability-zone ap-south-1a \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=public-1a}]'

aws ec2 create-subnet \
  --vpc-id $VPC_ID \
  --cidr-block 10.0.2.0/24 \
  --availability-zone ap-south-1b \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=public-1b}]'

# Create Internet Gateway (allows internet access)
aws ec2 create-internet-gateway \
  --tag-specifications 'ResourceType=internet-gateway,Tags=[{Key=Name,Value=flaskblog-igw}]'

# Note the InternetGatewayId
IGW_ID=igw-xxxxxxxxx

# Attach to VPC
aws ec2 attach-internet-gateway --vpc-id $VPC_ID --internet-gateway-id $IGW_ID

# Create route table and add route to internet
aws ec2 create-route-table --vpc-id $VPC_ID
# Note RouteTableId
RTB_ID=rtb-xxxxxxxxx

aws ec2 create-route \
  --route-table-id $RTB_ID \
  --destination-cidr-block 0.0.0.0/0 \
  --gateway-id $IGW_ID

# Associate subnets with route table
aws ec2 associate-route-table --route-table-id $RTB_ID --subnet-id SUBNET_1A_ID
aws ec2 associate-route-table --route-table-id $RTB_ID --subnet-id SUBNET_1B_ID
```

### Step 2.2 — Create Security Groups

Security groups are firewalls. They control what traffic can reach your resources.

```bash
# Security group for EC2 (web server)
aws ec2 create-security-group \
  --group-name flaskblog-ec2-sg \
  --description "FlaskBlog EC2 Security Group" \
  --vpc-id $VPC_ID

EC2_SG_ID=sg-xxxxxxxxx   # Note this

# Allow SSH from your IP only (get your IP: curl ifconfig.me)
aws ec2 authorize-security-group-ingress \
  --group-id $EC2_SG_ID \
  --protocol tcp --port 22 \
  --cidr YOUR_IP/32

# Allow HTTP
aws ec2 authorize-security-group-ingress \
  --group-id $EC2_SG_ID \
  --protocol tcp --port 80 \
  --cidr 0.0.0.0/0

# Allow HTTPS
aws ec2 authorize-security-group-ingress \
  --group-id $EC2_SG_ID \
  --protocol tcp --port 443 \
  --cidr 0.0.0.0/0

# Security group for RDS (database) — only allow from EC2
aws ec2 create-security-group \
  --group-name flaskblog-rds-sg \
  --description "FlaskBlog RDS Security Group" \
  --vpc-id $VPC_ID

RDS_SG_ID=sg-yyyyyyyyy

aws ec2 authorize-security-group-ingress \
  --group-id $RDS_SG_ID \
  --protocol tcp --port 5432 \
  --source-group $EC2_SG_ID   # Only EC2 can connect to DB

# Security group for ElastiCache (Redis)
aws ec2 create-security-group \
  --group-name flaskblog-redis-sg \
  --description "FlaskBlog Redis Security Group" \
  --vpc-id $VPC_ID

REDIS_SG_ID=sg-zzzzzzzzz

aws ec2 authorize-security-group-ingress \
  --group-id $REDIS_SG_ID \
  --protocol tcp --port 6379 \
  --source-group $EC2_SG_ID
```

### Step 2.3 — Create RDS PostgreSQL Database

RDS is AWS's managed database service. It handles backups, updates, and failover.

```bash
# Create subnet group for RDS (needs 2 subnets in different AZs)
aws rds create-db-subnet-group \
  --db-subnet-group-name flaskblog-subnet-group \
  --db-subnet-group-description "FlaskBlog DB Subnet Group" \
  --subnet-ids SUBNET_1A_ID SUBNET_1B_ID

# Create RDS PostgreSQL instance
aws rds create-db-instance \
  --db-instance-identifier flaskblog-db \
  --db-instance-class db.t3.micro \
  --engine postgres \
  --engine-version 15.4 \
  --master-username flaskblog \
  --master-user-password YOUR_STRONG_DB_PASSWORD \
  --db-name flaskblog \
  --allocated-storage 20 \
  --db-subnet-group-name flaskblog-subnet-group \
  --vpc-security-group-ids $RDS_SG_ID \
  --backup-retention-period 7 \
  --no-publicly-accessible \
  --storage-encrypted

# This takes ~5 minutes. Check status:
aws rds describe-db-instances \
  --db-instance-identifier flaskblog-db \
  --query 'DBInstances[0].DBInstanceStatus'

# Get the endpoint when status is 'available':
aws rds describe-db-instances \
  --db-instance-identifier flaskblog-db \
  --query 'DBInstances[0].Endpoint.Address'
# Output: flaskblog-db.xxxxxxxxx.ap-south-1.rds.amazonaws.com
```

### Step 2.4 — Create ElastiCache Redis

```bash
# Create subnet group for ElastiCache
aws elasticache create-cache-subnet-group \
  --cache-subnet-group-name flaskblog-redis-subnet \
  --cache-subnet-group-description "FlaskBlog Redis Subnet" \
  --subnet-ids SUBNET_1A_ID SUBNET_1B_ID

# Create Redis cluster
aws elasticache create-cache-cluster \
  --cache-cluster-id flaskblog-redis \
  --cache-node-type cache.t3.micro \
  --engine redis \
  --engine-version 7.0 \
  --num-cache-nodes 1 \
  --cache-subnet-group-name flaskblog-redis-subnet \
  --security-group-ids $REDIS_SG_ID

# Get endpoint when available (~3 minutes):
aws elasticache describe-cache-clusters \
  --cache-cluster-id flaskblog-redis \
  --show-cache-node-info \
  --query 'CacheClusters[0].CacheNodes[0].Endpoint.Address'
```

### Step 2.5 — Create S3 Bucket for Uploads

```bash
# Create bucket (name must be globally unique)
aws s3 mb s3://flaskblog-uploads-YOUR_ACCOUNT_ID --region ap-south-1

# Disable public access block (we'll serve files via pre-signed URLs or public read)
aws s3api put-public-access-block \
  --bucket flaskblog-uploads-YOUR_ACCOUNT_ID \
  --public-access-block-configuration \
    "BlockPublicAcls=false,IgnorePublicAcls=false,BlockPublicPolicy=false,RestrictPublicBuckets=false"

# Set bucket policy for public read (for user uploads like avatars/covers)
cat > /tmp/bucket-policy.json << 'EOF'
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "PublicReadGetObject",
    "Effect": "Allow",
    "Principal": "*",
    "Action": "s3:GetObject",
    "Resource": "arn:aws:s3:::flaskblog-uploads-YOUR_ACCOUNT_ID/*"
  }]
}
EOF
aws s3api put-bucket-policy \
  --bucket flaskblog-uploads-YOUR_ACCOUNT_ID \
  --policy file:///tmp/bucket-policy.json
```

---

## PART 3 — Docker Setup

### Step 3.1 — Create ECR Repository (Docker Registry on AWS)

ECR (Elastic Container Registry) is where you store your Docker images on AWS.

```bash
# Create repository
aws ecr create-repository \
  --repository-name flaskblog \
  --image-scanning-configuration scanOnPush=true

# Note the repositoryUri:
# 123456789.dkr.ecr.ap-south-1.amazonaws.com/flaskblog

ECR_URI=123456789.dkr.ecr.ap-south-1.amazonaws.com/flaskblog
```

### Step 3.2 — Build and Push Docker Image

```bash
# Log in to ECR
aws ecr get-login-password --region ap-south-1 | \
  docker login --username AWS --password-stdin 123456789.dkr.ecr.ap-south-1.amazonaws.com

# Build the image (from your project root where Dockerfile is)
cd flask_blog/
docker build -t flaskblog .

# Tag it with the ECR URI
docker tag flaskblog:latest $ECR_URI:latest

# Push to ECR
docker push $ECR_URI:latest

# Verify it's there
aws ecr describe-images --repository-name flaskblog
```

### Step 3.3 — Create Production docker-compose.yml on the Server

You'll create this file on the EC2 instance later. Here's what it looks like:

```yaml
# /home/ec2-user/flaskblog/docker-compose.prod.yml
version: '3.9'

services:
  web:
    image: 123456789.dkr.ecr.ap-south-1.amazonaws.com/flaskblog:latest
    container_name: flaskblog_web
    restart: unless-stopped
    env_file: .env
    volumes:
      - uploads:/app/app/static/uploads
    ports:
      - "8000:8000"
    command: >
      gunicorn
      --workers 4
      --bind 0.0.0.0:8000
      --timeout 60
      --access-logfile -
      --error-logfile -
      run:app

volumes:
  uploads:
```

---

## PART 4 — EC2 Instance Setup

### Step 4.1 — Create EC2 Key Pair

```bash
# Create key pair and save private key
aws ec2 create-key-pair \
  --key-name flaskblog-key \
  --query 'KeyMaterial' \
  --output text > ~/.ssh/flaskblog-key.pem

chmod 400 ~/.ssh/flaskblog-key.pem
```

### Step 4.2 — Launch EC2 Instance

```bash
# Get latest Amazon Linux 2023 AMI ID for your region
aws ec2 describe-images \
  --owners amazon \
  --filters "Name=name,Values=al2023-ami-*-x86_64" \
            "Name=state,Values=available" \
  --query 'sort_by(Images, &CreationDate)[-1].ImageId' \
  --output text
# Example output: ami-0f58b397bc5c1f2e8

# Launch instance
aws ec2 run-instances \
  --image-id ami-0f58b397bc5c1f2e8 \
  --instance-type t3.small \
  --key-name flaskblog-key \
  --security-group-ids $EC2_SG_ID \
  --subnet-id SUBNET_1A_ID \
  --associate-public-ip-address \
  --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":20,"VolumeType":"gp3"}}]' \
  --iam-instance-profile Name=flaskblog-ec2-role \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=flaskblog-server}]' \
  --user-data file:///tmp/userdata.sh

# Get public IP
aws ec2 describe-instances \
  --filters "Name=tag:Name,Values=flaskblog-server" \
  --query 'Reservations[0].Instances[0].PublicIpAddress'
```

### Step 4.3 — Create IAM Role for EC2 (to pull from ECR)

```bash
# Create trust policy
cat > /tmp/ec2-trust.json << 'EOF'
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "ec2.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF

# Create role
aws iam create-role \
  --role-name flaskblog-ec2-role \
  --assume-role-policy-document file:///tmp/ec2-trust.json

# Attach ECR read policy
aws iam attach-role-policy \
  --role-name flaskblog-ec2-role \
  --policy-arn arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly

# Create instance profile
aws iam create-instance-profile \
  --instance-profile-name flaskblog-ec2-role

aws iam add-role-to-instance-profile \
  --instance-profile-name flaskblog-ec2-role \
  --role-name flaskblog-ec2-role
```

### Step 4.4 — User Data Script (runs automatically on first boot)

Create `/tmp/userdata.sh`:

```bash
#!/bin/bash
set -e

# Update system
yum update -y

# Install Docker
yum install -y docker
systemctl start docker
systemctl enable docker
usermod -aG docker ec2-user

# Install Docker Compose
curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64" \
  -o /usr/local/bin/docker-compose
chmod +x /usr/local/bin/docker-compose

# Install Nginx
yum install -y nginx
systemctl enable nginx

# Install AWS CLI v2 (for ECR login)
yum install -y awscli

# Create app directory
mkdir -p /home/ec2-user/flaskblog
chown ec2-user:ec2-user /home/ec2-user/flaskblog

echo "Bootstrap complete. SSH in and run setup.sh"
```

---

## PART 5 — Server Configuration

### Step 5.1 — SSH Into the Server

```bash
ssh -i ~/.ssh/flaskblog-key.pem ec2-user@YOUR_EC2_PUBLIC_IP
```

### Step 5.2 — Create the App Directory Structure

```bash
# On the EC2 instance:
mkdir -p ~/flaskblog
cd ~/flaskblog

# Create the .env file with your production values
cat > .env << 'EOF'
FLASK_ENV=production
SECRET_KEY=your-generated-secret-key-here
DATABASE_URL=postgresql://flaskblog:YOUR_DB_PASSWORD@YOUR_RDS_ENDPOINT:5432/flaskblog
REDIS_URL=redis://YOUR_ELASTICACHE_ENDPOINT:6379/0
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=your@gmail.com
MAIL_PASSWORD=your-app-password
SITE_NAME=My Flask Blog
SITE_DESCRIPTION=Thoughts on Python and Flask
UPLOAD_FOLDER=/app/app/static/uploads
MAX_CONTENT_LENGTH=16777216
EOF

chmod 600 .env   # Only owner can read — important for security
```

### Step 5.3 — Create docker-compose.prod.yml

```bash
cat > docker-compose.prod.yml << 'EOF'
version: '3.9'
services:
  web:
    image: 123456789.dkr.ecr.ap-south-1.amazonaws.com/flaskblog:latest
    container_name: flaskblog_web
    restart: unless-stopped
    env_file: .env
    volumes:
      - uploads:/app/app/static/uploads
    ports:
      - "127.0.0.1:8000:8000"   # Only bind to localhost — Nginx proxies to it
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/api/v1/health"]
      interval: 30s
      timeout: 10s
      retries: 3
    command: >
      gunicorn
      --workers 4
      --bind 0.0.0.0:8000
      --timeout 60
      --worker-class sync
      --access-logfile -
      --error-logfile -
      --log-level info
      run:app

volumes:
  uploads:
    driver: local
EOF
```

### Step 5.4 — Configure Nginx

```bash
sudo cat > /etc/nginx/conf.d/flaskblog.conf << 'EOF'
# Rate limiting zones
limit_req_zone $binary_remote_addr zone=login:10m rate=5r/m;
limit_req_zone $binary_remote_addr zone=api:10m rate=30r/m;

server {
    listen 80;
    server_name YOUR_DOMAIN_OR_IP;

    client_max_body_size 20M;

    # Serve uploaded files directly (avatars, cover images)
    location /static/uploads/ {
        alias /home/ec2-user/flaskblog/uploads/;
        expires 7d;
        add_header Cache-Control "public";
    }

    # Rate limit login
    location /auth/login {
        limit_req zone=login burst=10 nodelay;
        proxy_pass http://127.0.0.1:8000;
        include /etc/nginx/proxy_params.conf;
    }

    # Rate limit API
    location /api/ {
        limit_req zone=api burst=50 nodelay;
        proxy_pass http://127.0.0.1:8000;
        include /etc/nginx/proxy_params.conf;
    }

    # Everything else to Flask
    location / {
        proxy_pass http://127.0.0.1:8000;
        include /etc/nginx/proxy_params.conf;
    }
}
EOF

# Create proxy params file
sudo cat > /etc/nginx/proxy_params.conf << 'EOF'
proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_redirect off;
proxy_read_timeout 60s;
proxy_connect_timeout 10s;
EOF

# Test and reload
sudo nginx -t && sudo systemctl reload nginx
```

### Step 5.5 — Pull and Start the Application

```bash
cd ~/flaskblog

# Log in to ECR (IAM role handles credentials automatically)
aws ecr get-login-password --region ap-south-1 | \
  docker login --username AWS --password-stdin 123456789.dkr.ecr.ap-south-1.amazonaws.com

# Pull latest image
docker-compose -f docker-compose.prod.yml pull

# Start the container
docker-compose -f docker-compose.prod.yml up -d

# Check it's running
docker-compose -f docker-compose.prod.yml ps
docker-compose -f docker-compose.prod.yml logs --tail=50

# Run database migrations
docker-compose -f docker-compose.prod.yml exec web flask db upgrade

# Seed the database (optional — creates admin user and sample data)
docker-compose -f docker-compose.prod.yml exec web flask seed-db

# Test it's working
curl http://localhost:8000/api/v1/health
```

---

## PART 6 — HTTPS with SSL (Let's Encrypt)

You need a domain name pointing to your EC2 IP for this step.

### Step 6.1 — Point Your Domain to EC2

In your domain registrar's DNS settings:
```
A record:  yourdomain.com    →  YOUR_EC2_PUBLIC_IP
A record:  www.yourdomain.com →  YOUR_EC2_PUBLIC_IP
```

Wait 5-10 minutes for DNS to propagate, then test:
```bash
ping yourdomain.com   # Should resolve to your EC2 IP
```

### Step 6.2 — Install Certbot and Get SSL Certificate

```bash
# Install certbot
sudo yum install -y certbot python3-certbot-nginx

# Get certificate (replace with your domain)
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com \
  --non-interactive --agree-tos --email your@email.com

# Certbot automatically edits your nginx.conf to add HTTPS
# Test renewal (runs every 90 days automatically)
sudo certbot renew --dry-run

# Set up auto-renewal cron
echo "0 12 * * * root /usr/bin/certbot renew --quiet" | sudo tee /etc/cron.d/certbot
```

---

## PART 7 — Deploy Updates (CI/CD Workflow)

Every time you update your code, follow these steps:

```bash
# On your LOCAL machine:

# 1. Build new image
docker build -t flaskblog .

# 2. Tag with version AND latest
docker tag flaskblog:latest $ECR_URI:latest
docker tag flaskblog:latest $ECR_URI:v1.0.1   # optional versioning

# 3. Push to ECR
aws ecr get-login-password --region ap-south-1 | \
  docker login --username AWS --password-stdin 123456789.dkr.ecr.ap-south-1.amazonaws.com
docker push $ECR_URI:latest

# 4. SSH to server and pull
ssh -i ~/.ssh/flaskblog-key.pem ec2-user@YOUR_EC2_IP

# On the SERVER:
cd ~/flaskblog
docker-compose -f docker-compose.prod.yml pull
docker-compose -f docker-compose.prod.yml up -d --no-deps web
docker-compose -f docker-compose.prod.yml exec web flask db upgrade
```

### Automate with a Deploy Script

Save this as `deploy.sh` on your local machine:

```bash
#!/bin/bash
set -e

ECR_URI="123456789.dkr.ecr.ap-south-1.amazonaws.com/flaskblog"
EC2_HOST="ec2-user@YOUR_EC2_IP"
KEY="~/.ssh/flaskblog-key.pem"
REGION="ap-south-1"

echo "🏗  Building Docker image..."
docker build -t flaskblog .

echo "📦  Pushing to ECR..."
aws ecr get-login-password --region $REGION | \
  docker login --username AWS --password-stdin $ECR_URI
docker tag flaskblog:latest $ECR_URI:latest
docker push $ECR_URI:latest

echo "🚀  Deploying to EC2..."
ssh -i $KEY $EC2_HOST << 'REMOTE'
  cd ~/flaskblog
  aws ecr get-login-password --region ap-south-1 | \
    docker login --username AWS --password-stdin 123456789.dkr.ecr.ap-south-1.amazonaws.com
  docker-compose -f docker-compose.prod.yml pull
  docker-compose -f docker-compose.prod.yml up -d --no-deps web
  docker-compose -f docker-compose.prod.yml exec -T web flask db upgrade
  echo "✅ Deployment complete"
REMOTE
```

```bash
chmod +x deploy.sh
./deploy.sh   # Run this every time you want to deploy
```

---

## PART 8 — Monitoring and Maintenance

### View Application Logs

```bash
# Live logs
docker-compose -f docker-compose.prod.yml logs -f web

# Last 100 lines
docker-compose -f docker-compose.prod.yml logs --tail=100 web

# Nginx access logs
sudo tail -f /var/log/nginx/access.log

# Nginx error logs
sudo tail -f /var/log/nginx/error.log
```

### Check Resource Usage

```bash
# Container stats (CPU, memory)
docker stats flaskblog_web

# Disk space
df -h

# Memory
free -h
```

### Database Backups

RDS automatically backs up your database daily (7-day retention set earlier).

Manual backup:
```bash
aws rds create-db-snapshot \
  --db-instance-identifier flaskblog-db \
  --db-snapshot-identifier flaskblog-manual-$(date +%Y%m%d)
```

### Restart the Application

```bash
# Graceful restart (zero downtime)
docker-compose -f docker-compose.prod.yml up -d --no-deps web

# Hard restart
docker-compose -f docker-compose.prod.yml restart web
```

---

## 💰 Estimated Monthly AWS Cost

| Service | Type | Cost/month |
|---|---|---|
| EC2 | t3.small (2 vCPU, 2GB RAM) | ~$17 |
| RDS | db.t3.micro PostgreSQL | ~$15 |
| ElastiCache | cache.t3.micro Redis | ~$13 |
| Data Transfer | ~10GB outbound | ~$1 |
| ECR | Storage | ~$0.50 |
| Route 53 | 1 hosted zone | ~$0.50 |
| **Total** | | **~$47/month** |

**To reduce costs:**
- Use `t3.micro` instead of `t3.small` for EC2 (free tier eligible)
- Skip ElastiCache and use `SimpleCache` in Flask for low-traffic sites
- Use SQLite on EC2 instead of RDS for very small projects (not recommended)
- Free tier: 750 hours/month t2.micro EC2 + 750 hours/month db.t3.micro RDS for 12 months

---

## 🔒 Security Checklist

Before going live, verify:

- [ ] `DEBUG = False` in production config
- [ ] `SECRET_KEY` is random and not in git
- [ ] `.env` file has `chmod 600` (owner read-only)
- [ ] RDS is `--no-publicly-accessible` (only EC2 can reach it)
- [ ] Redis security group allows only EC2
- [ ] SSH only allows your IP in security group
- [ ] HTTPS enabled with valid SSL certificate
- [ ] `SESSION_COOKIE_SECURE = True` in production config
- [ ] Database password is strong (20+ random chars)
- [ ] ECR image scanning enabled

---

## 🆘 Troubleshooting

**Container won't start:**
```bash
docker-compose -f docker-compose.prod.yml logs web
# Common cause: wrong DATABASE_URL or SECRET_KEY missing in .env
```

**502 Bad Gateway from Nginx:**
```bash
# Flask isn't running or crashed
docker-compose -f docker-compose.prod.yml ps
docker-compose -f docker-compose.prod.yml up -d web
```

**Database connection refused:**
```bash
# Check RDS security group allows EC2 on port 5432
# Check DATABASE_URL format: postgresql://user:pass@host:5432/dbname
docker-compose -f docker-compose.prod.yml exec web python3 -c \
  "from app import create_app; from app.extensions import db; app = create_app(); app.app_context().push(); db.engine.connect(); print('DB OK')"
```

**Static files not loading:**
```bash
# Make sure Nginx is running and the alias path is correct
sudo nginx -t
sudo systemctl status nginx
```

**SSL certificate expired:**
```bash
sudo certbot renew
sudo systemctl reload nginx
```