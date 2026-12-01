# Deploying Course Compass

One-time set-up of the GCP side, done by hand. After it, every merge to `main` deploys through the
`deploy` job in `.gitlab-ci.yml`. The design is in [docs/spec.md → Hosting and
deploy](spec.md#hosting-and-deploy); this file is only the steps.

No key or password is stored in GitLab. CI signs in with Workload Identity Federation (WIF), and the
VM reaches Vertex AI through its attached service account.

## 0. Project, credit and variables

Use the GCP project and $50 education credit you set up for P3 (P3 guide, Part 1); the team needs
only one VM, in one member's project. The same credit also pays for Vertex AI calls, so:

- If the P3 VM (`production-web-server`) still exists, stop or delete it and release its IP (P3
  guide, Part 10) once P3 grading is final. It costs about $3.50 a day while running.
- `e2-medium` costs roughly $0.80 a day running; it must stay up from the due date through the
  Dec 11 expo (requirements.md T6). Keep the budget alert from the P3 guide.

Run everything in one shell (Cloud Shell works). Fill in the project ID; the rest are fixed names.

```sh
PROJECT_ID=<your-project-id>
REGION=us-central1
ZONE=us-central1-a
REPO_PATH=cdis/cs/courses/aicoding/fa26/student-repos/final-project/project-5-coursecompass
VM_SA=compass-vm@$PROJECT_ID.iam.gserviceaccount.com
DEPLOY_SA=compass-deploy@$PROJECT_ID.iam.gserviceaccount.com

gcloud config set project $PROJECT_ID
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
```

## 1. APIs

```sh
gcloud services enable compute.googleapis.com iap.googleapis.com aiplatform.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com oslogin.googleapis.com
```

## 2. Service accounts

```sh
# The VM's identity: may call Vertex AI, nothing else.
gcloud iam service-accounts create compass-vm --display-name "Course Compass VM"
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member serviceAccount:$VM_SA --role roles/aiplatform.user

# CI's identity: may SSH to the VM through IAP, nothing else.
gcloud iam service-accounts create compass-deploy --display-name "Course Compass CI deploy"
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member serviceAccount:$DEPLOY_SA --role roles/iap.tunnelResourceAccessor
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member serviceAccount:$DEPLOY_SA --role roles/compute.viewer
gcloud iam service-accounts add-iam-policy-binding $VM_SA \
  --member serviceAccount:$DEPLOY_SA --role roles/iam.serviceAccountUser
```

`roles/compute.osAdminLogin` is granted on the VM itself in step 4, so it covers that VM only.

## 3. Static IP and firewall

```sh
gcloud compute addresses create compass-ip --region $REGION
IP=$(gcloud compute addresses describe compass-ip --region $REGION --format='value(address)')
echo "PUBLIC_HOST will be $IP.sslip.io"

gcloud compute firewall-rules create compass-web \
  --allow tcp:80,tcp:443 --source-ranges 0.0.0.0/0 --target-tags compass
gcloud compute firewall-rules create compass-ssh-iap \
  --allow tcp:22 --source-ranges 35.235.240.0/20 --target-tags compass
```

The default network usually has `default-allow-ssh` (port 22 from anywhere). The spec allows SSH only
through IAP. If no other VM in this project needs it, delete it:
`gcloud compute firewall-rules delete default-allow-ssh`.

## 4. The VM

```sh
gcloud compute instances create compass-vm --zone $ZONE \
  --machine-type e2-medium --image-family debian-12 --image-project debian-cloud \
  --boot-disk-size 30GB --address $IP --tags compass \
  --service-account $VM_SA --scopes cloud-platform \
  --metadata enable-oslogin=TRUE

gcloud compute instances add-iam-policy-binding compass-vm --zone $ZONE \
  --member serviceAccount:$DEPLOY_SA --role roles/compute.osAdminLogin
```

Then SSH in through IAP and install Docker (Docker's own Debian repository, which includes the
Compose plugin):

```sh
gcloud compute ssh compass-vm --zone $ZONE --tunnel-through-iap
```

On the VM:

```sh
sudo apt-get update && sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/debian $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
sudo mkdir -p /opt/compass/releases
```

Still on the VM, create `/opt/compass/.env` (never in git). Use long random passwords, for example
from `openssl rand -base64 24`, and put your IP in `PUBLIC_HOST`:

```sh
sudo tee /opt/compass/.env > /dev/null <<'EOF'
APP_ENV=prod
PUBLIC_HOST=<IP>.sslip.io
MODEL_PROVIDER=vertex
GOOGLE_CLOUD_PROJECT=<your-project-id>
GEMINI_MODEL=gemini-3.8-flash
GEMINI_LOCATION=global
ADVISOR_THINKING_LEVEL=low
MYSQL_DATABASE=compass
MYSQL_USER=compass
MYSQL_PASSWORD=<random>
MYSQL_ROOT_PASSWORD=<random>
HTTP_PORT=80
HTTPS_PORT=443
EOF
sudo chmod 600 /opt/compass/.env
```

## 5. Workload Identity Federation for GitLab

As in the P3 guide (Part 5, Option B), with this repository's path and the branch `main` instead of
`production` (requirements.md T6). Only a pipeline on this repo's protected `main` may sign in as
`compass-deploy`. If the P3 project already has a `gitlab` pool from P3, it is tied to the P3 repo:
use a new pool name here (for example `gitlab-compass`) and in `WIF_PROVIDER`.

```sh
gcloud iam workload-identity-pools create gitlab --location=global

gcloud iam workload-identity-pools providers create-oidc gitlab --location=global \
  --workload-identity-pool=gitlab \
  --issuer-uri=https://git.doit.wisc.edu/ --allowed-audiences=https://git.doit.wisc.edu \
  --attribute-mapping='google.subject=assertion.project_id + ":" + assertion.ref,attribute.project_path=assertion.project_path' \
  --attribute-condition="assertion.project_path == '$REPO_PATH' && assertion.ref == 'main' && assertion.ref_protected == 'true'"

# A brand-new service account can take a minute to become usable, so retry (from the P3 guide).
retry() { for i in $(seq 1 12); do "$@" && return; echo "Not ready yet, retrying in 10s..."; sleep 10; done; return 1; }
retry gcloud iam service-accounts add-iam-policy-binding $DEPLOY_SA \
  --role=roles/iam.workloadIdentityUser --format=none \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/gitlab/attribute.project_path/$REPO_PATH"

echo "WIF_PROVIDER: projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/gitlab/providers/gitlab"
```

`ref_protected == 'true'` means `main` must be a protected branch (Settings → Repository →
Protected branches). Check that it is; otherwise every deploy is refused at sign-in.

If a grant in step 2 fails with "does not exist", the new service account isn't ready yet: wrap that
command in the same `retry`.

## 6. Fill in `.gitlab-ci.yml`

In the `deploy` job's `variables:` set `GCP_PROJECT_ID`, the `WIF_PROVIDER` printed above, and
`PUBLIC_HOST` (`<IP>.sslip.io`). None of them is secret. (Done for `compass-bali5`,
`34.170.245.215`.)

## 7. First deploy and the certificate

1. Merge to `main`. The job deploys and checks health over HTTP, because there is no certificate yet.
2. On the VM, get the certificate, then restart nginx so it switches to the HTTPS config:

   ```sh
   cd /opt/compass/current
   sudo docker compose run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/acme \
     -d <IP>.sslip.io --agree-tos --register-unsafely-without-email
   sudo docker compose restart nginx
   ```

3. Create the admin: `sudo docker compose exec api python -m app.users create-admin <username>`
   (once that command exists).
4. Put `https://<IP>.sslip.io` in `README.md`.

## Roll back

Point `current` at an older release and rerun compose. A release with a migration can only roll
forward.

```sh
sudo ln -sfn /opt/compass/releases/<older-sha> /opt/compass/current
cd /opt/compass/current && sudo docker compose --profile prod up -d --build --remove-orphans
```

## Change the advisor's thinking level

For the [thinking-level comparison](spec.md#thinking-level-comparison). Edit
`ADVISOR_THINKING_LEVEL` in `/opt/compass/.env` (`default`, `minimal`, `low`, `medium` or `high`),
then recreate the API so it reads the file again (`restart` would keep the old value):

```sh
sudo nano /opt/compass/.env
cd /opt/compass/current && sudo docker compose --profile prod up -d api
```

A value outside that list stops the API at start-up, so check `/api/health` afterwards. The next
deploy keeps the value, because every release links the same `.env`.

