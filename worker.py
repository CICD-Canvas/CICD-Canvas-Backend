import os, time
import boto3
from boto3.dynamodb.conditions import Attr
from botocore.config import Config
from dotenv import load_dotenv
load_dotenv()  # now os.getenv() reads from .env automatically


AWS_REGION  = os.getenv("AWS_REGION", "us-east-1")
AWS_PROFILE = os.getenv("AWS_PROFILE") or os.getenv("AWS_DEFAULT_PROFILE")  # optional
DDB_TABLE   = os.getenv("DDB_JOBS_TABLE", "cicdgen_jobs")
S3_BUCKET   = os.getenv("S3_BUCKET")

def session():
    if AWS_PROFILE:
        return boto3.session.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
    return boto3.session.Session(region_name=AWS_REGION)

_sess = session()
ddb   = _sess.resource("dynamodb", config=Config(retries={"max_attempts":5,"mode":"standard"}))
s3    = _sess.client("s3", config=Config(retries={"max_attempts":5,"mode":"standard"}))
table = ddb.Table(DDB_TABLE)

def claim_one():
    """
    Find a job with status missing or QUEUED and atomically set it to IN_PROGRESS.
    """
    res = table.scan(
        FilterExpression=Attr("status").not_exists() | Attr("status").eq("QUEUED"),
        Limit=1,
    )
    items = res.get("Items", [])
    if not items:
        return None

    job = items[0]
    job_id = job["jobId"]

    # Conditional claim to avoid multiple workers doing the same job.
    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression="SET #s = :inprog",
        ConditionExpression="attribute_not_exists(#s) OR #s = :queued",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":inprog": "IN_PROGRESS", ":queued": "QUEUED"},
    )
    job["status"] = "IN_PROGRESS"
    return job

def process(job):
    """
    Write a result file to S3 and return info with a presigned URL.
    """
    job_id = job["jobId"]
    key = f"{job_id}/result.txt"
    body = f"Build OK for job {job_id}\n".encode()
    s3.put_object(Bucket=S3_BUCKET, Key=key, Body=body)
    url = s3.generate_presigned_url("get_object", Params={"Bucket": S3_BUCKET, "Key": key}, ExpiresIn=3600)
    return {"key": key, "url": url}

def mark_done(job_id, info):
    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression="SET #s = :done, #i = :info",
        ExpressionAttributeNames={"#s": "status", "#i": "info"},
        ExpressionAttributeValues={":done": "DONE", ":info": info},
    )

def main():
    if not S3_BUCKET:
        raise SystemExit("S3_BUCKET not set")
    print("Worker running… (Ctrl+C to stop)")
    while True:
        try:
            job = claim_one()
            if not job:
                time.sleep(2)
                continue
            info = process(job)
            mark_done(job["jobId"], info)
            print("Processed:", job["jobId"])
        except Exception as e:
            print("Worker error:", e)
            time.sleep(2)

if __name__ == "__main__":
    main()
