# CI/CD Tiny API

This is a minimal **FastAPI** application designed to manage CI/CD pipeline jobs. It uses **AWS DynamoDB** for job status tracking and **AWS S3** for artifact storage.

## Features

* **Health Check**: Basic endpoint to check API status.
* **AWS Identity Check**: Endpoint to verify the AWS credentials being used (`sts:GetCallerIdentity`).
* **Pipeline Creation**: Creates a new pipeline job entry in DynamoDB with a `QUEUED` status.
* **Pipeline Status Retrieval**: Fetches the status and details of a specific job from DynamoDB.
* **Artifact Upload**: Uploads a file to an S3 bucket and returns a time-limited pre-signed URL for access.

## Prerequisites

1.  **Python 3.8+**
2.  **AWS Account** and **Credentials** configured.
3.  A **DynamoDB Table** and an **S3 Bucket** created in your AWS account.

## Setup

### 1. Installation

# create & activate venv
python -m venv .venv

# Windows (Git Bash):
source .venv/Scripts/activate

# install deps
pip install -r requirements.txt

### 2. Set environment variables
API_PORT=8080
AWS_REGION=us-east-1
AWS_PROFILE=mayank_acc
DDB_JOBS_TABLE=cicdgen_jobs
S3_BUCKET=cicdgen-artifacts-mayank

### 3. Run
uvicorn app:app --host 0.0.0.0 --port 8080 --reload

python worker.py ## in a different shell

### create a job 
JOB_ID=$(curl -s -X POST http://localhost:8080/api/v1/pipelines \
  -H 'Content-Type: application/json' \
  -d '{"name":"build-main"}' \
  | python -c "import sys,json;print(json.load(sys.stdin)['jobId'])")
echo "JOB_ID=$JOB_ID"

# read it back
curl -s "http://localhost:8080/api/v1/pipelines/$JOB_ID"
# → {"jobId":"...","name":"build-main","status":"QUEUED"}

### upload an artifact
echo "hello from ci" > artifact.txt
curl -s -X POST http://localhost:8080/api/v1/pipelines/artifacts/upload \
  -F job_id="$JOB_ID" \
  -F file=@artifact.txt
# → {"bucket":"...","key":"<JOB_ID>/artifact.txt","url":"https://..."}


### watch status change 
while true; do curl -s "http://localhost:8080/api/v1/pipelines/$JOB_ID"; echo; sleep 2; done



