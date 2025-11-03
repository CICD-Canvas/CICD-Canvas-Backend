from dotenv import load_dotenv
load_dotenv()  # now os.getenv() reads from .env automatically
import os
from uuid import uuid4
from typing import Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
import boto3
from botocore.config import Config

API_PORT       = int(os.getenv("API_PORT", "8080"))

AWS_REGION     = os.getenv("AWS_REGION", "us-east-1")
AWS_PROFILE    = os.getenv("AWS_PROFILE") or os.getenv("AWS_DEFAULT_PROFILE")

DDB_TABLE      = os.getenv("DDB_JOBS_TABLE", "cicdgen_jobs")
S3_BUCKET      = os.getenv("S3_BUCKET")  # required for uploads
S3_PRESIGN_EXP = int(os.getenv("S3_PRESIGN_EXP", "3600"))


_session = None
_ddb = None
_s3 = None

def aws_session():
    global _session
    if not _session:
        if AWS_PROFILE:
            _session = boto3.session.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
        else:
            _session = boto3.session.Session(region_name=AWS_REGION)
    return _session

def ddb():
    global _ddb
    if not _ddb:
        _ddb = aws_session().resource(
            "dynamodb",
            config=Config(retries={"max_attempts": 5, "mode": "standard"})
        )
    return _ddb

def s3():
    global _s3
    if not _s3:
        _s3 = aws_session().client(
            "s3",
            config=Config(retries={"max_attempts": 5, "mode": "standard"})
        )
    return _s3

app = FastAPI(title="CI/CD Tiny API")

class PipelineCreate(BaseModel):
    name: str
    # if omitted or "__AUTO__", we expect <jobId>/artifact.txt to be uploaded before processing
    requiredKey: Optional[str] = "__AUTO__"

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/aws/whoami")
def aws_whoami():
    try:
        idn = aws_session().client("sts").get_caller_identity()
        return {"profile_used": AWS_PROFILE, "region": AWS_REGION, "caller_identity": idn}
    except Exception as e:
        return {"error": str(e), "profile_used": AWS_PROFILE, "region": AWS_REGION}

@app.post("/api/v1/pipelines", status_code=201)
def create_pipeline(payload: PipelineCreate):
    try:
        table = ddb().Table(DDB_TABLE)
        job_id = str(uuid4())

        # decide the required key
        required_key = payload.requiredKey
        if not required_key or required_key == "__AUTO__":
            required_key = f"{job_id}/artifact.txt"

        item = {
            "jobId": job_id,
            "name": payload.name,
            "status": "QUEUED",
            "requiredKey": required_key,
        }
        table.put_item(Item=item)
        return {"jobId": job_id, "status": "QUEUED", "requiredKey": required_key}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DDB error: {e}")

@app.get("/api/v1/pipelines/{job_id}")
def get_pipeline(job_id: str):
    try:
        table = ddb().Table(DDB_TABLE)
        res = table.get_item(Key={"jobId": job_id})
        item = res.get("Item")
        if not item:
            raise HTTPException(status_code=404, detail="Not found")
        return item
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DDB error: {e}")

@app.post("/api/v1/pipelines/artifacts/upload")
def upload_artifact(job_id: str = Form(...), file: UploadFile = File(...)):
    if not S3_BUCKET:
        raise HTTPException(status_code=500, detail="S3_BUCKET not set in environment")
    key = f"{job_id}/{file.filename}"
    try:
        s3().upload_fileobj(file.file, S3_BUCKET, key)
        url = s3().generate_presigned_url(
            "get_object",
            Params={"Bucket": S3_BUCKET, "Key": key},
            ExpiresIn=S3_PRESIGN_EXP,
        )
        return {"bucket": S3_BUCKET, "key": key, "url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"S3 error: {e}")
