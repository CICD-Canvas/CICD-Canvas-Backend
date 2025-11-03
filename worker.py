import os, time
import boto3
from boto3.dynamodb.conditions import Attr
from botocore.config import Config
from botocore.exceptions import ClientError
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

def s3_exists(bucket: str, key: str) -> bool:
    """
    Check if an object exists in S3 without downloading it.
    We only use this to gate job processing; we don't upload anything.
    """
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as e:
        # 404 means not found; anything else is a real error
        if e.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
            return False
        raise

def claim_one():
    """
    Find a job that is QUEUED or WAITING_FOR_ARTIFACT.
    If its requiredKey exists in S3, atomically set it to IN_PROGRESS and return it.
    Otherwise set it to WAITING_FOR_ARTIFACT and skip.
    """
    res = table.scan(
        FilterExpression=Attr("status").not_exists() | Attr("status").is_in(["QUEUED","WAITING_FOR_ARTIFACT"]),
        Limit=5,
    )
    for job in res.get("Items", []):
        job_id = job["jobId"]
        required_key = job.get("requiredKey", f"{job_id}/artifact.txt")

        # If a required artifact is specified, ensure it exists before claiming
        if S3_BUCKET and required_key and not s3_exists(S3_BUCKET, required_key):
            table.update_item(
                Key={"jobId": job_id},
                UpdateExpression="SET #s = :waiting",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":waiting": "WAITING_FOR_ARTIFACT"},
            )
            continue

        # Claim atomically so two workers don't double-process
        table.update_item(
            Key={"jobId": job_id},
            UpdateExpression="SET #s = :inprog",
            ConditionExpression="attribute_not_exists(#s) OR #s IN (:queued,:waiting)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":inprog": "IN_PROGRESS",
                ":queued": "QUEUED",
                ":waiting": "WAITING_FOR_ARTIFACT",
            },
        )
        job["status"] = "IN_PROGRESS"
        job["requiredKey"] = required_key
        return job

    return None


def mark_done(job_id, info):
    
    expr   = "SET #s = :done"
    names  = {"#s": "status"}
    values = {":done": "DONE"}

    if info is not None:
        expr += ", #i = :info"
        names["#i"]   = "info"
        values[":info"] = info

    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression=expr,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )

def main():
    print("Worker running… (Ctrl+C to stop)")
    while True:
        try:
            job = claim_one()
            if not job:
                time.sleep(2)
                continue

            # no processing step; just mark DONE
            mark_done(job["jobId"], None)
            print("Processed (DONE):", job["jobId"])
        except Exception as e:
            print("Worker error:", e)
            time.sleep(2)


if __name__ == "__main__":
    main()
