"""
One-time AWS resource provisioning script for CaptureMoments.
Run this on EC2 (with an IAM role) or locally with AWS credentials configured:
    python aws_setup.py
"""

import json
import boto3
from botocore.exceptions import ClientError

from config import Config


def create_dynamodb_tables(dynamodb_client):
    tables = [
        {
            "TableName": Config.DYNAMODB_USERS_TABLE,
            "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "email", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "email-index",
                    "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        },
        {
            "TableName": Config.DYNAMODB_PHOTOGRAPHERS_TABLE,
            "KeySchema": [{"AttributeName": "photographer_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "photographer_id", "AttributeType": "S"},
                {"AttributeName": "user_id", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "user_id-index",
                    "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        },
        {
            "TableName": Config.DYNAMODB_BOOKINGS_TABLE,
            "KeySchema": [{"AttributeName": "booking_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "booking_id", "AttributeType": "S"},
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "photographer_id", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "user_id-index",
                    "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "photographer_id-index",
                    "KeySchema": [{"AttributeName": "photographer_id", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
        },
    ]

    for spec in tables:
        name = spec["TableName"]
        try:
            dynamodb_client.describe_table(TableName=name)
            print(f"[DynamoDB] Table already exists: {name}")
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ResourceNotFoundException":
                raise
            print(f"[DynamoDB] Creating table: {name} ...")
            dynamodb_client.create_table(
                TableName=name,
                KeySchema=spec["KeySchema"],
                AttributeDefinitions=spec["AttributeDefinitions"],
                GlobalSecondaryIndexes=spec["GlobalSecondaryIndexes"],
                BillingMode="PAY_PER_REQUEST",
            )
            waiter = dynamodb_client.get_waiter("table_exists")
            waiter.wait(TableName=name)
            print(f"[DynamoDB] Table active: {name}")


def ensure_s3_bucket(s3_client):
    bucket = Config.S3_BUCKET_NAME
    if not bucket:
        print("[S3] Skipped (S3_BUCKET_NAME is empty in .env).")
        return

    try:
        s3_client.head_bucket(Bucket=bucket)
        print(f"[S3] Bucket already exists: {bucket}")
    except ClientError:
        print(f"[S3] Creating bucket: {bucket} in {Config.AWS_REGION} ...")
        if Config.AWS_REGION == "us-east-1":
            s3_client.create_bucket(Bucket=bucket)
        else:
            s3_client.create_bucket(
                Bucket=bucket,
                CreateBucketConfiguration={"LocationConstraint": Config.AWS_REGION},
            )
        print(f"[S3] Bucket created: {bucket}")

    cors_config = {
        "CORSRules": [
            {
                "AllowedHeaders": ["*"],
                "AllowedMethods": ["GET", "PUT", "POST", "HEAD"],
                "AllowedOrigins": ["*"],
                "ExposeHeaders": ["ETag"],
                "MaxAgeSeconds": 3000,
            }
        ]
    }
    s3_client.put_bucket_cors(Bucket=bucket, CORSConfiguration=cors_config)
    print(f"[S3] CORS policy applied to bucket: {bucket}")


def ensure_sns_topic(sns_client):
    if Config.SNS_TOPIC_ARN:
        print(f"[SNS] Using configured SNS_TOPIC_ARN: {Config.SNS_TOPIC_ARN}")
        return

    topic_name = "capturemoments-notifications"
    response = sns_client.create_topic(Name=topic_name)
    arn = response["TopicArn"]
    print(f"[SNS] Topic ready: {arn}")
    print(f"      Add this to backend/.env -> SNS_TOPIC_ARN={arn}")


def main():
    print(f"Provisioning CaptureMoments AWS resources in region: {Config.AWS_REGION}")
    dynamo_kwargs = {"region_name": Config.AWS_REGION}
    if Config.DYNAMODB_ENDPOINT_URL:
        dynamo_kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL

    dynamodb_client = boto3.client("dynamodb", **dynamo_kwargs)
    create_dynamodb_tables(dynamodb_client)

    if not Config.DYNAMODB_ENDPOINT_URL:
        s3_client = boto3.client("s3", region_name=Config.AWS_REGION)
        sns_client = boto3.client("sns", region_name=Config.AWS_REGION)
        ensure_s3_bucket(s3_client)
        ensure_sns_topic(sns_client)

    print(json.dumps({"status": "ready", "region": Config.AWS_REGION}, indent=2))


if __name__ == "__main__":
    main()
