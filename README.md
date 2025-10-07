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

Install the required Python packages:

```bash
pip install fastapi uvicorn pydantic python-dotenv boto3